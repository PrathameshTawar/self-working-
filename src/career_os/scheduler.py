"""Milestone 5: Controlled Autonomy — APScheduler, Budget Controller, and Daily Digest."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from career_os.api.deps import get_kill_switch, record_audit, set_kill_switch
from career_os.config import Settings
from career_os.models import (
    ApprovalRecord,
    EmailDraftRecord,
    OpportunityRecord,
    SystemStateRecord,
)


class BudgetExceededError(RuntimeError):
    """Raised when monthly AI spend reaches CAREER_OS_MONTHLY_BUDGET_USD."""


def get_monthly_spend(db: Session) -> float:
    row = db.get(SystemStateRecord, "monthly_spend_usd")
    return float(row.value) if row else 0.0


def record_ai_spend(db: Session, cost_usd: float, settings: Settings, actor: str = "system") -> float:
    """Add AI spend and enforce the monthly budget cap."""
    current = get_monthly_spend(db)
    updated = round(current + max(cost_usd, 0.0), 6)

    row = db.get(SystemStateRecord, "monthly_spend_usd")
    if row is None:
        db.add(SystemStateRecord(key="monthly_spend_usd", value=str(updated)))
    else:
        row.value = str(updated)

    record_audit(db, "ai_spend_recorded", actor, "system_kv", "monthly_spend_usd", {"added": cost_usd, "total": updated})

    if updated > settings.monthly_budget_usd:
        set_kill_switch(db, active=True, reason=f"Monthly AI budget exceeded (${updated:.2f} > ${settings.monthly_budget_usd:.2f})", actor="budget_controller")
        raise BudgetExceededError(f"Monthly AI budget exceeded: ${updated:.2f}")

    return updated


def build_daily_digest(db: Session, settings: Settings) -> dict[str, Any]:
    """Generate structured morning/evening operational digest."""
    stopped, reason = get_kill_switch(db)
    pending_approvals = db.scalar(select(func.count(ApprovalRecord.id)).where(ApprovalRecord.status == "PENDING")) or 0
    emails_accepted = db.scalar(select(func.count(EmailDraftRecord.id)).where(EmailDraftRecord.status == "ACCEPTED")) or 0
    emails_bounced = db.scalar(select(func.count(EmailDraftRecord.id)).where(EmailDraftRecord.status == "BOUNCED")) or 0

    top_opps = db.scalars(
        select(OpportunityRecord).order_by(OpportunityRecord.fit_score.desc()).limit(5)
    ).all()

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "kill_switch": stopped,
        "paused_reason": reason,
        "pending_approvals": pending_approvals,
        "emails": {
            "accepted": emails_accepted,
            "bounced": emails_bounced,
            "daily_cap": min(settings.daily_send_cap, 15),
        },
        "budget": {
            "monthly_spend_usd": get_monthly_spend(db),
            "monthly_limit_usd": settings.monthly_budget_usd,
        },
        "top_opportunities": [
            {
                "id": o.id,
                "title": o.title,
                "company": o.company,
                "location": o.location,
                "fit_score": o.fit_score,
                "status": o.status,
            }
            for o in top_opps
        ],
    }


def create_scheduler(heartbeat_fn) -> BackgroundScheduler:
    """Create APScheduler instance for periodic heartbeat and digest jobs."""
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(heartbeat_fn, "interval", minutes=30, id="career_os_heartbeat", replace_existing=True)
    return scheduler
