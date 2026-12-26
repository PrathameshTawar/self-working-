"""Excel (.xlsx) Tracker & Targets sync + 6-day follow-up scheduler."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import openpyxl
from sqlalchemy import select
from sqlalchemy.orm import Session

from career_os.api.deps import record_audit
from career_os.checker import check_draft, load_profile
from career_os.config import Settings
from career_os.models import ApprovalRecord, ContactRecord, EmailDraftRecord
from career_os.verify_email import default_mx_resolver, load_blocklist, verify_email

OPT_OUT_LINE = "If this isn't relevant right now, just reply 'stop' to opt out and I won't follow up."


def import_targets_from_xlsx(
    xlsx_path: Path,
    db: Session,
    settings: Settings,
    mx_resolver: Callable[[str], bool] = default_mx_resolver,
) -> dict[str, int]:
    """Read 'Targets' sheet from the CareerOS Excel workbook, verify emails, and import valid contacts."""
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    if "Targets" not in wb.sheetnames:
        raise ValueError("Workbook is missing a 'Targets' sheet")

    ws = wb["Targets"]
    headers = [str(cell.value or "").strip().lower() for cell in ws[1]]
    col_idx = {name: i for i, name in enumerate(headers) if name}

    blocklist = load_blocklist(settings.do_not_send_path)
    stats = {"imported": 0, "skipped_blocklist": 0, "skipped_invalid": 0, "skipped_duplicate": 0, "empty_rows": 0}

    for row in ws.iter_rows(min_row=2, values_only=True):
        if not any(row):
            stats["empty_rows"] += 1
            continue

        def _get(col: str) -> str:
            idx = col_idx.get(col)
            if idx is None or idx >= len(row):
                return ""
            return str(row[idx] or "").strip()

        company = _get("company")
        city = _get("city")
        role = _get("target role")
        contact_name = _get("contact name")
        contact_role = _get("contact role")
        notes = _get("notes")
        # Support email either in 'email' column or inside 'contact name' / 'notes' if formatted as email
        email = _get("email").lower()
        if not email and "@" in contact_name:
            email = contact_name.lower()

        if not email:
            stats["skipped_invalid"] += 1
            continue

        check = verify_email(email, blocklist=blocklist, mx_resolver=mx_resolver)
        if not check.valid:
            if check.reason == "in_do_not_send_blocklist":
                stats["skipped_blocklist"] += 1
            else:
                stats["skipped_invalid"] += 1
            continue

        existing = db.scalar(select(ContactRecord).where(ContactRecord.email == email))
        if existing is not None:
            stats["skipped_duplicate"] += 1
            continue

        ctype = "founder" if "founder" in contact_role.lower() or "cto" in contact_role.lower() else "recruiter"
        rec = ContactRecord(
            name=contact_name or "there",
            email=email,
            company=company,
            role=role or contact_role,
            contact_type=ctype,
            notes=f"{city} | {notes}".strip(" |"),
            mx_valid=True,
            status="active",
        )
        db.add(rec)
        db.flush()
        stats["imported"] += 1
        record_audit(db, "xlsx_contact_imported", "excel_sync", "contact", rec.id, {"email": email, "company": company})

    db.commit()
    return stats


def prepare_followup_drafts(
    db: Session,
    settings: Settings,
    followup_after_days: int = 6,
    limit: int = 10,
) -> dict[str, int]:
    """Create 6-day follow-up drafts for ACCEPTED/sent initial emails with no reply."""
    profile = load_profile(settings.profile_path)
    cutoff = datetime.now(timezone.utc) - timedelta(days=followup_after_days)

    initial_sent = db.scalars(
        select(EmailDraftRecord).where(
            EmailDraftRecord.campaign_step == "initial",
            EmailDraftRecord.status.in_(("ACCEPTED", "DELIVERED")),
            EmailDraftRecord.updated_at <= cutoff,
        )
    ).all()

    created = 0
    for orig in initial_sent:
        if created >= limit:
            break
        contact = db.get(ContactRecord, orig.contact_id)
        if contact is None or contact.status != "active":
            continue

        existing_fu = db.scalar(
            select(EmailDraftRecord).where(
                EmailDraftRecord.contact_id == contact.id,
                EmailDraftRecord.campaign_step == "followup_1",
                EmailDraftRecord.channel == "email",
            )
        )
        if existing_fu is not None:
            continue

        subject = f"Re: {orig.subject}"
        body = (
            f"Hi {contact.name or 'there'},\n\n"
            f"Following up briefly on my note below regarding AI engineering roles at {contact.company or 'your team'}. "
            f"I'm an AI Engineer at Gigze (LangGraph, FastAPI, AWS) and previously SWE at Wells Fargo.\n\n"
            f"Happy to share my resume or a quick demo if you're hiring.\n\n"
            f"Best,\nPratham\n\n"
            f"{OPT_OUT_LINE}"
        )
        check = check_draft(subject=subject, body=body, profile=profile, channel="email", recipient_company=contact.company)
        fu = EmailDraftRecord(
            contact_id=contact.id,
            campaign_step="followup_1",
            channel="email",
            subject=subject,
            body=body,
            status="DRAFT" if check.passed else "FAILED",
            checker_passed=check.passed,
            checker_notes="; ".join(check.reasons),
        )
        db.add(fu)
        db.flush()
        if check.passed:
            db.add(
                ApprovalRecord(
                    entity_type="email_draft",
                    entity_id=fu.id,
                    title=f"Follow-up #1 to {contact.name} <{contact.email}>",
                    summary=f"Subject: {subject}",
                    status="PENDING",
                )
            )
            created += 1
            record_audit(db, "followup_draft_prepared", "excel_sync", "email_draft", fu.id, {"contact_id": contact.id})

    db.commit()
    return {"followups_created": created}
