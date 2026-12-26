"""Deterministic Orchestrator (plain Python code, never an LLM)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from career_os.checker import check_draft, load_profile
from career_os.config import Settings
from career_os.db import Database
from career_os.drafter import generate_email_draft
from career_os.gmail_client import AuthExpiredError, EmailTransport
from career_os.triage import TriageResult, classify_incoming_message
from career_os.verify_email import append_to_blocklist


class Orchestrator:
    """Coordinates drafting, checking, crash recovery, sending, and triage."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        transport: EmailTransport,
        alert_fn: Callable[[str], None] | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.transport = transport
        self.alert_fn = alert_fn or (lambda msg: None)

    def _alert(self, message: str) -> None:
        self.alert_fn(message)

    def prepare_outreach_batch(self, limit: int = 15, campaign_step: str = "initial") -> dict[str, int]:
        """Draft emails for active MX-valid contacts and run the deterministic Fact-Checker."""
        profile = load_profile(self.settings.profile_path)
        examples = self.db.get_confirmed_feedback_examples()
        contacts = self.db.list_active_contacts_without_draft(campaign_step=campaign_step, channel="email")[:limit]

        stats = {"created": 0, "passed_check": 0, "rejected_check": 0}
        for contact in contacts:
            subject, body = generate_email_draft(contact, profile, examples, self.settings)
            draft_id = self.db.create_draft(
                contact_id=contact["id"],
                subject=subject,
                body=body,
                campaign_step=campaign_step,
                channel="email",
            )
            stats["created"] += 1
            res = check_draft(
                subject=subject,
                body=body,
                profile=profile,
                channel="email",
                recipient_company=contact.get("company", ""),
            )
            self.db.update_draft_check(draft_id, passed=res.passed, notes="; ".join(res.reasons))
            if res.passed:
                stats["passed_check"] += 1
            else:
                stats["rejected_check"] += 1

        self.db.record_heartbeat("orchestrator")
        return stats

    def send_approved_batch(self) -> dict[str, Any]:
        """Send approved drafts with hard daily cap, kill-switch, bounce guard, and crash recovery."""
        self.db.record_heartbeat("orchestrator")

        if self.db.is_stopped():
            return {"sent": 0, "skipped_stopped": True, "errors": 0}

        # 1. Crash recovery: reconcile any drafts stuck in 'sending'
        recovery = self.db.recover_stuck_sending_drafts(
            lambda d: self.transport.find_sent_message(d["recipient_email"], d["subject"])
        )

        # 2. Bounce / spam-block circuit breaker
        if self.db.count_bounces_today() > 2:
            self.db.set_kill_switch(True, reason="More than 2 bounces/blocks today", actor="orchestrator")
            self._alert("PAUSED: More than 2 bounces or blocks detected today.")
            return {"sent": 0, "paused_bounces": True, "recovery": recovery}

        # 3. Hard daily cap (never exceeds 15)
        cap = min(self.settings.daily_send_cap, 15)
        approved = self.db.list_drafts_by_status("approved", limit=100)

        sent_count = 0
        error_count = 0
        for draft in approved:
            if not self.db.claim_draft_for_sending(draft["id"], daily_cap=cap):
                break
            try:
                msg_id = self.transport.send_email(
                    to_email=draft["contact_email"],
                    subject=draft["subject"],
                    body=draft["body"],
                )
                self.db.mark_draft_sent(draft["id"], msg_id)
                sent_count += 1
            except AuthExpiredError as exc:
                self.db.mark_draft_failed(draft["id"], str(exc))
                self.db.set_kill_switch(True, reason=f"Auth expired: {exc}", actor="orchestrator")
                self._alert(f"PAUSED: Gmail auth expired/revoked: {exc}")
                error_count += 1
                break
            except Exception as exc:
                self.db.mark_draft_failed(draft["id"], str(exc))
                error_count += 1

        return {"sent": sent_count, "errors": error_count, "recovery": recovery}

    def process_inbox_triage(self) -> list[TriageResult]:
        """Read inbox messages as untrusted data, update bounce/opt-out state, flag interviews."""
        try:
            messages = self.transport.fetch_recent_inbox()
        except AuthExpiredError as exc:
            self.db.set_kill_switch(True, reason=f"Auth expired during triage: {exc}", actor="orchestrator")
            self._alert(f"PAUSED: Gmail auth expired during triage: {exc}")
            return []

        results: list[TriageResult] = []
        for msg in messages:
            res = classify_incoming_message(msg)
            results.append(res)
            if res.category in ("bounce", "blocked", "opt_out") and res.affected_email:
                status_map = {"bounce": "bounced", "blocked": "blocked", "opt_out": "opted_out"}
                status = status_map[res.category]
                self.db.mark_contact_status(res.affected_email, status, actor="triage", reason=res.summary)
                append_to_blocklist(self.settings.do_not_send_path, res.affected_email, reason=res.category)
            elif res.category == "interview_invite":
                self._alert(f"Interview invite detected from {msg.sender}: {msg.subject}")

        if self.db.count_bounces_today() > 2:
            self.db.set_kill_switch(True, reason="Bounce threshold exceeded during triage", actor="orchestrator")
            self._alert("PAUSED: Bounce/block threshold exceeded (>2 today).")

        self.db.record_heartbeat("orchestrator")
        return results

    def check_heartbeat(self, now: datetime | None = None) -> tuple[bool, str]:
        """Return (healthy, message). Alerts if orchestrator missed its scheduled run."""
        last_str = self.db.get_heartbeat("orchestrator")
        if not last_str:
            msg = "HEARTBEAT ALERT: Orchestrator has never recorded a run."
            self._alert(msg)
            return False, msg

        last_dt = datetime.fromisoformat(last_str)
        current = now or datetime.now(timezone.utc)
        age = current - last_dt
        if age > timedelta(minutes=self.settings.heartbeat_max_age_minutes):
            msg = f"HEARTBEAT ALERT: Last run was {int(age.total_seconds() // 60)}m ago."
            self._alert(msg)
            return False, msg

        return True, "ok"
