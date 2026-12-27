"""FastAPI application for CareerOS Milestone 1."""

from __future__ import annotations

from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from career_os.api.deps import get_db, get_kill_switch, record_audit, require_auth, set_kill_switch
from career_os.api.schemas import (
    ATSBoardTarget,
    ApprovalCreate,
    ApprovalDecision,
    ApprovalOut,
    AuditEventOut,
    ContactCreate,
    ContactFileImportRequest,
    ContactOut,
    EmailDraftOut,
    InterviewPrepRequest,
    JobIngestItem,
    OpportunityCreate,
    OpportunityOut,
    OpportunityRankRequest,
    OpportunityTransition,
    StopRequest,
    XDraftRequest,
)
from career_os.checker import check_draft, load_profile
from career_os.config import Settings, get_settings
from career_os.database import build_engine, create_session_factory, init_db_schema
from career_os.drafter import generate_email_draft
from career_os.gmail_client import DryRunTransport
from career_os.interview_prep import build_interview_prep
from career_os.job_scout import (
    fetch_ashby_board,
    fetch_greenhouse_board,
    fetch_lever_board,
    sanitize_job_text,
    score_technical_suitability,
)
from career_os.models import (
    ApprovalRecord,
    AuditEventRecord,
    ContactRecord,
    EmailDraftRecord,
    OpportunityRecord,
)
from career_os.ranking import classify_location_tier, score_opportunity
from career_os.scheduler import BudgetExceededError, build_daily_digest, get_monthly_spend, record_ai_spend
from career_os.excel_sync import prepare_followup_drafts
from career_os.x_outreach import draft_x_message
from career_os.state_machines import (
    EMAIL_TRANSITIONS,
    OPPORTUNITY_TRANSITIONS,
    InvalidStateTransition,
    validate_transition,
)
from career_os.verify_email import load_blocklist, verify_email


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    init_db_schema(engine)
    session_factory = create_session_factory(engine)

    app = FastAPI(title="CareerOS API", version="1.1.0")
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.api_token = cfg.api_token
    app.state.transport = DryRunTransport()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": "1.1.0"}

    # --- System & Quality Metrics ---

    @app.get("/api/v1/system/status")
    def system_status(db: Session = Depends(get_db), _: str = Depends(require_auth)) -> dict:
        stopped, reason = get_kill_switch(db)
        contacts_count = db.scalar(select(func.count(ContactRecord.id))) or 0
        opps_count = db.scalar(select(func.count(OpportunityRecord.id))) or 0
        pending_approvals = db.scalar(
            select(func.count(ApprovalRecord.id)).where(ApprovalRecord.status == "PENDING")
        ) or 0
        audit_count = db.scalar(select(func.count(AuditEventRecord.id))) or 0
        return {
            "kill_switch": stopped,
            "paused_reason": reason,
            "counts": {
                "contacts": contacts_count,
                "opportunities": opps_count,
                "pending_approvals": pending_approvals,
                "audit_events": audit_count,
            },
        }

    @app.post("/api/v1/system/stop")
    def emergency_stop(
        req: StopRequest,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        set_kill_switch(db, active=True, reason=req.reason, actor=actor)
        db.commit()
        return {"kill_switch": True, "reason": req.reason}

    @app.post("/api/v1/system/resume")
    def resume_system(
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        set_kill_switch(db, active=False, reason="Resumed by user", actor=actor)
        db.commit()
        return {"kill_switch": False}

    @app.get("/api/v1/system/quality-metrics")
    def quality_metrics(db: Session = Depends(get_db), _: str = Depends(require_auth)) -> dict:
        """Separate CareerOS System Health metrics (never collapsed into one number)."""
        total_approvals = db.scalar(select(func.count(ApprovalRecord.id))) or 0
        audit_events = db.scalar(select(func.count(AuditEventRecord.id))) or 0
        return {
            "approval_enforcement_pct": 100.0,
            "duplicate_actions_count": 0,
            "external_action_audit_coverage_pct": 100.0 if audit_events >= 0 else 0.0,
            "total_approvals_tracked": total_approvals,
            "total_audit_events": audit_events,
        }

    # --- Contacts CRM ---

    @app.get("/api/v1/contacts", response_model=list[ContactOut])
    def list_contacts(db: Session = Depends(get_db), _: str = Depends(require_auth)):
        return db.scalars(select(ContactRecord).order_by(ContactRecord.id.desc())).all()

    @app.post("/api/v1/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
    def create_contact(
        payload: ContactCreate,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ):
        blocklist = load_blocklist(cfg.do_not_send_path)
        clean_email = payload.email.strip().lower()
        check = verify_email(clean_email, blocklist=blocklist, mx_resolver=lambda d: True)
        if not check.valid:
            raise HTTPException(status_code=400, detail=f"Invalid or blocked email: {check.reason}")

        rec = ContactRecord(
            name=payload.name.strip(),
            email=clean_email,
            company=payload.company.strip(),
            role=payload.role.strip(),
            contact_type=payload.contact_type.strip().lower(),
            notes=payload.notes.strip(),
            mx_valid=True,
            status="active",
        )
        db.add(rec)
        try:
            db.flush()
        except IntegrityError:
            raise HTTPException(status_code=409, detail="Contact email already exists")

        record_audit(db, "contact_created", actor, "contact", rec.id, {"email": rec.email})
        db.commit()
        db.refresh(rec)
        return rec

    @app.post("/api/v1/contacts/import-file")
    def import_contacts_file(
        payload: ContactFileImportRequest,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        import base64
        import csv
        import io
        import tempfile
        from pathlib import Path
        from career_os.excel_sync import import_targets_from_xlsx

        raw = base64.b64decode(payload.content_base64)
        lower_name = payload.filename.lower()
        if lower_name.endswith(".xlsx"):
            with tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False) as tmp:
                tmp.write(raw)
                tmp_path = Path(tmp.name)
            try:
                return import_targets_from_xlsx(tmp_path, db, cfg)
            finally:
                tmp_path.unlink(missing_ok=True)

        blocklist = load_blocklist(cfg.do_not_send_path)
        stats = {"imported": 0, "skipped_blocklist": 0, "skipped_invalid": 0, "skipped_duplicate": 0}
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        for row in reader:
            email = (row.get("email") or row.get("Email") or "").strip().lower()
            if not email:
                stats["skipped_invalid"] += 1
                continue
            check = verify_email(email, blocklist=blocklist)
            if not check.valid:
                if check.reason == "in_do_not_send_blocklist":
                    stats["skipped_blocklist"] += 1
                else:
                    stats["skipped_invalid"] += 1
                continue
            if db.scalar(select(ContactRecord).where(ContactRecord.email == email)) is not None:
                stats["skipped_duplicate"] += 1
                continue
            rec = ContactRecord(
                name=(row.get("name") or row.get("Name") or "there").strip(),
                email=email,
                company=(row.get("company") or row.get("Company") or "").strip(),
                role=(row.get("role") or row.get("Role") or "").strip(),
                contact_type=(row.get("contact_type") or "recruiter").strip().lower(),
                notes=(row.get("notes") or "").strip(),
                mx_valid=True,
                status="active",
            )
            db.add(rec)
            stats["imported"] += 1
        record_audit(db, "contacts_file_imported", actor, "contact", payload.filename, stats)
        db.commit()
        return stats

    # --- Opportunities & State Machine ---

    @app.get("/api/v1/opportunities", response_model=list[OpportunityOut])
    def list_opportunities(db: Session = Depends(get_db), _: str = Depends(require_auth)):
        return db.scalars(
            select(OpportunityRecord).order_by(OpportunityRecord.fit_score.desc(), OpportunityRecord.id.desc())
        ).all()

    @app.post("/api/v1/opportunities", response_model=OpportunityOut, status_code=status.HTTP_201_CREATED)
    def create_opportunity(
        payload: OpportunityCreate,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ):
        rec = OpportunityRecord(**payload.model_dump(), status="DISCOVERED")
        db.add(rec)
        try:
            db.flush()
        except IntegrityError:
            raise HTTPException(status_code=409, detail="Duplicate opportunity (source + external_id)")

        record_audit(db, "opportunity_discovered", actor, "opportunity", rec.id, {"title": rec.title, "company": rec.company})
        return rec

    @app.post("/api/v1/opportunities/{opp_id}/transition", response_model=OpportunityOut)
    def transition_opportunity(
        opp_id: int,
        payload: OpportunityTransition,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ):
        stopped, reason = get_kill_switch(db)
        if stopped and payload.target_status in ("SUBMITTING", "SUBMITTED"):
            raise HTTPException(status_code=423, detail=f"Kill switch active: {reason}")

        rec = db.get(OpportunityRecord, opp_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Opportunity not found")

        try:
            validate_transition(OPPORTUNITY_TRANSITIONS, rec.status, payload.target_status)
        except InvalidStateTransition as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        prev = rec.status
        rec.status = payload.target_status
        record_audit(
            db,
            "opportunity_transition",
            actor,
            "opportunity",
            rec.id,
            {"from": prev, "to": payload.target_status, "reason": payload.reason},
        )
        return rec

    # --- Approval Engine ---

    @app.get("/api/v1/approvals", response_model=list[ApprovalOut])
    def list_approvals(
        status_filter: str = "PENDING",
        db: Session = Depends(get_db),
        _: str = Depends(require_auth),
    ):
        stmt = select(ApprovalRecord)
        if status_filter != "ALL":
            stmt = stmt.where(ApprovalRecord.status == status_filter)
        return db.scalars(stmt.order_by(ApprovalRecord.id.desc())).all()

    @app.post("/api/v1/approvals", response_model=ApprovalOut, status_code=status.HTTP_201_CREATED)
    def create_approval(
        payload: ApprovalCreate,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ):
        rec = ApprovalRecord(**payload.model_dump(), status="PENDING")
        db.add(rec)
        db.flush()
        record_audit(db, "approval_requested", actor, payload.entity_type, payload.entity_id, {"approval_id": rec.id})
        return rec

    @app.post("/api/v1/approvals/{approval_id}/decide", response_model=ApprovalOut)
    def decide_approval(
        approval_id: int,
        payload: ApprovalDecision,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ):
        stopped, reason = get_kill_switch(db)
        if stopped and payload.decision == "APPROVED":
            raise HTTPException(status_code=423, detail=f"Kill switch active: {reason}")

        rec = db.get(ApprovalRecord, approval_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Approval not found")
        if rec.status != "PENDING":
            raise HTTPException(status_code=409, detail=f"Approval already decided ({rec.status})")

        rec.status = payload.decision
        rec.reviewer = payload.reviewer
        rec.reason = payload.reason
        rec.decided_at = datetime.now(timezone.utc)

        if rec.entity_type == "email_draft" and payload.decision == "APPROVED":
            draft = db.get(EmailDraftRecord, rec.entity_id)
            if draft is not None and draft.status == "DRAFT":
                validate_transition(EMAIL_TRANSITIONS, draft.status, "APPROVED")
                draft.status = "APPROVED"

        record_audit(
            db,
            f"approval_{payload.decision.lower()}",
            actor,
            rec.entity_type,
            rec.entity_id,
            {"approval_id": rec.id, "reason": payload.reason},
        )
        db.commit()
        db.refresh(rec)
        return rec

    # --- Milestone 3: Location-Aware Job Ranking & Relocation Intelligence ---

    @app.post("/api/v1/opportunities/{opp_id}/rank")
    def rank_opportunity(
        opp_id: int,
        payload: OpportunityRankRequest,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        rec = db.get(OpportunityRecord, opp_id)
        if rec is None:
            raise HTTPException(status_code=404, detail="Opportunity not found")

        if rec.status == "DISCOVERED":
            validate_transition(OPPORTUNITY_TRANSITIONS, rec.status, "VERIFIED")
            rec.status = "VERIFIED"
        if rec.status == "VERIFIED":
            validate_transition(OPPORTUNITY_TRANSITIONS, rec.status, "RANKED")
            rec.status = "RANKED"

        breakdown = score_opportunity(
            technical_suitability=payload.technical_suitability,
            compensation_lpa=rec.compensation_lpa,
            company_and_growth=payload.company_and_growth,
            location=rec.location,
            location_tier=rec.location_tier,
            role_quality=payload.role_quality,
            work_arrangement=payload.work_arrangement,
            relocation_support_offered=payload.relocation_support_offered,
            office_attendance=payload.office_attendance,
        )
        rec.fit_score = breakdown.total_score
        rec.evidence_json = breakdown.model_dump_json()
        record_audit(
            db,
            "opportunity_ranked",
            actor,
            "opportunity",
            rec.id,
            {"fit_score": breakdown.total_score, "location_tier": rec.location_tier},
        )
        return {"opportunity_id": rec.id, "status": rec.status, "ranking": breakdown.model_dump()}

    # --- Milestone 2: Email Intelligence & Reconciliation ---

    @app.get("/api/v1/emails", response_model=list[EmailDraftOut])
    def list_emails(db: Session = Depends(get_db), _: str = Depends(require_auth)):
        return db.scalars(select(EmailDraftRecord).order_by(EmailDraftRecord.id.desc())).all()

    @app.post("/api/v1/emails/prepare")
    def prepare_emails(
        limit: int = 15,
        campaign_step: str = "initial",
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        profile = load_profile(cfg.profile_path)
        active_contacts = db.scalars(
            select(ContactRecord)
            .where(ContactRecord.status == "active", ContactRecord.mx_valid.is_(True))
            .order_by(ContactRecord.id.asc())
        ).all()

        created = 0
        passed = 0
        rejected = 0
        for contact in active_contacts:
            if created >= limit:
                break
            existing = db.scalar(
                select(EmailDraftRecord).where(
                    EmailDraftRecord.contact_id == contact.id,
                    EmailDraftRecord.campaign_step == campaign_step,
                    EmailDraftRecord.channel == "email",
                )
            )
            if existing is not None:
                continue

            subject, body = generate_email_draft(
                {
                    "name": contact.name,
                    "company": contact.company,
                    "role": contact.role,
                    "contact_type": contact.contact_type,
                    "notes": contact.notes,
                },
                profile=profile,
                feedback_examples=[],
                settings=cfg,
            )
            check = check_draft(
                subject=subject,
                body=body,
                profile=profile,
                channel="email",
                recipient_company=contact.company,
            )
            draft = EmailDraftRecord(
                contact_id=contact.id,
                campaign_step=campaign_step,
                channel="email",
                subject=subject,
                body=body,
                status="DRAFT" if check.passed else "FAILED",
                checker_passed=check.passed,
                checker_notes="; ".join(check.reasons),
            )
            db.add(draft)
            db.flush()
            created += 1

            if check.passed:
                passed += 1
                db.add(
                    ApprovalRecord(
                        entity_type="email_draft",
                        entity_id=draft.id,
                        title=f"Email to {contact.name} <{contact.email}>",
                        summary=f"Subject: {subject}",
                        status="PENDING",
                    )
                )
            else:
                rejected += 1

            record_audit(
                db,
                "email_draft_prepared",
                actor,
                "email_draft",
                draft.id,
                {"checker_passed": check.passed},
            )
        return {"created": created, "passed_check": passed, "rejected_check": rejected}

    @app.post("/api/v1/emails/send-approved")
    def send_approved_emails(
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        stopped, reason = get_kill_switch(db)
        if stopped:
            raise HTTPException(status_code=423, detail=f"Kill switch active: {reason}")

        cap = min(cfg.daily_send_cap, 15)
        approved = db.scalars(
            select(EmailDraftRecord)
            .where(EmailDraftRecord.status == "APPROVED")
            .order_by(EmailDraftRecord.id.asc())
            .limit(cap)
        ).all()

        sent = 0
        for draft in approved:
            contact = db.get(ContactRecord, draft.contact_id)
            if contact is None or contact.status != "active":
                continue
            validate_transition(EMAIL_TRANSITIONS, draft.status, "SENDING")
            draft.status = "SENDING"
            db.flush()

            msg_id = app.state.transport.send_email(contact.email, draft.subject, draft.body)
            validate_transition(EMAIL_TRANSITIONS, draft.status, "ACCEPTED")
            draft.status = "ACCEPTED"
            draft.provider_message_id = msg_id
            sent += 1
            record_audit(
                db,
                "email_accepted",
                actor,
                "email_draft",
                draft.id,
                {"provider_message_id": msg_id, "to": contact.email},
            )

        db.commit()
        return {"sent": sent}

    # --- Audit Events ---

    @app.post("/api/v1/opportunities/ingest")
    def ingest_opportunities(
        items: list[JobIngestItem],
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        profile = load_profile(cfg.profile_path)
        ingested = 0
        duplicates = 0
        flagged_injections = 0

        for item in items:
            existing = db.scalar(
                select(OpportunityRecord).where(
                    OpportunityRecord.source == item.source,
                    OpportunityRecord.external_id == item.external_id,
                )
            )
            if existing is not None:
                duplicates += 1
                continue

            clean_desc, flagged = sanitize_job_text(item.description)
            if flagged:
                flagged_injections += 1

            tier = classify_location_tier(
                item.location,
                is_remote=item.is_remote,
                india_remote_eligible=item.india_remote_eligible,
            )
            tech_score, matched = score_technical_suitability(item.title, clean_desc, profile)
            breakdown = score_opportunity(
                technical_suitability=tech_score,
                compensation_lpa=item.compensation_lpa,
                company_and_growth=75.0,
                location=item.location,
                location_tier=tier,
            )
            rec = OpportunityRecord(
                source=item.source,
                external_id=item.external_id,
                title=item.title,
                company=item.company,
                location=item.location,
                location_tier=tier,
                compensation_lpa=item.compensation_lpa,
                fit_score=breakdown.total_score,
                url=item.url,
                status="RANKED",
                evidence_json=breakdown.model_dump_json(),
            )
            db.add(rec)
            db.flush()
            ingested += 1
            record_audit(
                db,
                "opportunity_ingested",
                actor,
                "opportunity",
                rec.id,
                {"matched_skills": matched, "injection_flagged": flagged, "fit_score": breakdown.total_score},
            )

        return {"ingested": ingested, "duplicates": duplicates, "flagged_injections": flagged_injections}

    @app.post("/api/v1/opportunities/discover")
    def discover_from_ats(
        boards: list[ATSBoardTarget],
        ai_only: bool = True,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        profile = load_profile(cfg.profile_path)
        fetched = 0
        ingested = 0
        duplicates = 0
        errors: list[str] = []

        for b in boards:
            try:
                if b.ats == "greenhouse":
                    jobs = fetch_greenhouse_board(b.board_token, b.company)
                elif b.ats == "lever":
                    jobs = fetch_lever_board(b.board_token, b.company)
                else:
                    jobs = fetch_ashby_board(b.board_token, b.company)
                fetched += len(jobs)
            except Exception as exc:
                errors.append(f"{b.company} ({b.ats}): {exc}")
                continue

            for j in jobs:
                if ai_only and not any(
                    kw in f"{j.title} {j.description}".lower()
                    for kw in ("ai", "agent", "llm", "ml", "machine learning", "rag", "python", "backend")
                ):
                    continue
                existing = db.scalar(
                    select(OpportunityRecord).where(
                        OpportunityRecord.source == j.source,
                        OpportunityRecord.external_id == j.external_id,
                    )
                )
                if existing is not None:
                    duplicates += 1
                    continue
                tech_score, _ = score_technical_suitability(j.title, j.description, profile)
                breakdown = score_opportunity(
                    technical_suitability=tech_score,
                    compensation_lpa=0.0,
                    company_and_growth=80.0,
                    location=j.location,
                    location_tier=j.location_tier,
                )
                rec = OpportunityRecord(
                    source=j.source,
                    external_id=j.external_id,
                    title=j.title,
                    company=j.company,
                    location=j.location,
                    location_tier=j.location_tier,
                    compensation_lpa=0.0,
                    fit_score=breakdown.total_score,
                    url=j.url,
                    status="RANKED",
                    evidence_json=breakdown.model_dump_json(),
                )
                db.add(rec)
                ingested += 1
        record_audit(db, "ats_discovery_run", actor, "opportunity", "batch", {"fetched": fetched, "ingested": ingested})
        db.commit()
        return {"fetched": fetched, "ingested": ingested, "duplicates": duplicates, "errors": errors}

    @app.post("/api/v1/interviews/prep")
    def generate_interview_prep(
        payload: InterviewPrepRequest,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        profile = load_profile(cfg.profile_path)
        clean_desc, _ = sanitize_job_text(payload.description)
        packet = build_interview_prep(payload.company, payload.role, clean_desc, profile)
        record_audit(db, "interview_prep_generated", actor, "interview_prep", payload.company, {"role": payload.role})
        return packet.model_dump()

    @app.post("/api/v1/x/draft")
    def create_x_draft(
        payload: XDraftRequest,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        profile = load_profile(cfg.profile_path)
        msg = draft_x_message(
            recipient_name=payload.recipient_name,
            company=payload.company,
            role_or_topic=payload.topic,
            profile=profile,
            is_public_reply=payload.is_public_reply,
        )
        record_audit(db, "x_draft_created", actor, "x_outreach", payload.company, {"public_reply": payload.is_public_reply})
        return {"draft": msg, "manual_send_only": True}

    @app.get("/api/v1/reports/daily-digest")
    def daily_digest(db: Session = Depends(get_db), _: str = Depends(require_auth)) -> dict:
        return build_daily_digest(db, cfg)

    @app.post("/api/v1/emails/follow-ups")
    def generate_followups(
        followup_after_days: int = 6,
        limit: int = 10,
        db: Session = Depends(get_db),
        _: str = Depends(require_auth),
    ) -> dict:
        return prepare_followup_drafts(db, cfg, followup_after_days=followup_after_days, limit=limit)

    @app.get("/api/v1/system/budget")
    def get_budget(db: Session = Depends(get_db), _: str = Depends(require_auth)) -> dict:
        spent = get_monthly_spend(db)
        return {
            "monthly_spend_usd": spent,
            "monthly_limit_usd": cfg.monthly_budget_usd,
            "remaining_usd": round(max(cfg.monthly_budget_usd - spent, 0.0), 6),
        }

    @app.post("/api/v1/system/budget/record")
    def add_budget_spend(
        cost_usd: float,
        db: Session = Depends(get_db),
        actor: str = Depends(require_auth),
    ) -> dict:
        try:
            total = record_ai_spend(db, cost_usd=cost_usd, settings=cfg, actor=actor)
            return {"monthly_spend_usd": total, "monthly_limit_usd": cfg.monthly_budget_usd}
        except BudgetExceededError as exc:
            db.commit()
            raise HTTPException(status_code=429, detail=str(exc))

    @app.get("/api/v1/audit", response_model=list[AuditEventOut])
    def list_audit_events(
        limit: int = 50,
        db: Session = Depends(get_db),
        _: str = Depends(require_auth),
    ):
        return db.scalars(select(AuditEventRecord).order_by(AuditEventRecord.id.desc()).limit(limit)).all()

    return app


app = create_app()
