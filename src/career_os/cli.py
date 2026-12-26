"""Typer CLI for Career OS Phase 0 + Phase 1 operations."""

from __future__ import annotations

from pathlib import Path
import typer

from career_os.checker import load_profile
from career_os.config import get_settings
from career_os.db import Database
from career_os.gmail_client import DryRunTransport, GmailAPITransport
from career_os.orchestrator import Orchestrator
from career_os.telegram_bot import build_telegram_app
from career_os.verify_email import import_contacts_csv
from career_os.x_outreach import draft_x_message

app = typer.Typer(help="Career OS — Deterministic Job Hunt Agent System")


def _build_orchestrator(live: bool = False) -> tuple[Database, Orchestrator]:
    settings = get_settings()
    db = Database(settings.db_path)
    if live and not settings.dry_run:
        transport = GmailAPITransport(
            credentials_path=settings.gmail_credentials_path,
            token_path=settings.gmail_token_path,
            sender_email=settings.gmail_sender_email,
        )
    else:
        transport = DryRunTransport()
    orch = Orchestrator(db=db, settings=settings, transport=transport, alert_fn=lambda m: typer.echo(f"[ALERT] {m}"))
    return db, orch


@app.command("import-contacts")
def cmd_import_contacts(csv_path: Path = typer.Argument(..., exists=True)) -> None:
    """Verify and import contacts from a CSV file into SQLite."""
    settings = get_settings()
    db = Database(settings.db_path)
    stats = import_contacts_csv(csv_path, db=db, blocklist_path=settings.do_not_send_path)
    typer.echo(f"Import complete: {stats}")


@app.command("prepare-drafts")
def cmd_prepare_drafts(limit: int = 15) -> None:
    """Generate outreach drafts and run the Fact-Checker."""
    _, orch = _build_orchestrator(live=False)
    stats = orch.prepare_outreach_batch(limit=limit)
    typer.echo(f"Drafts prepared: {stats}")


@app.command("list-pending")
def cmd_list_pending() -> None:
    """List drafts awaiting user approval."""
    settings = get_settings()
    db = Database(settings.db_path)
    drafts = db.list_drafts_by_status("pending_approval")
    if not drafts:
        typer.echo("No drafts pending approval.")
        return
    for d in drafts:
        typer.echo(f"#{d['id']} | {d['contact_name']} <{d['contact_email']}> | {d['subject']}")


@app.command("approve")
def cmd_approve(draft_id: int) -> None:
    """Approve a draft by ID for sending."""
    settings = get_settings()
    db = Database(settings.db_path)
    ok = db.approve_draft(draft_id, actor="cli_user")
    typer.echo("Approved." if ok else "Draft not found or not in pending_approval.")


@app.command("send-approved")
def cmd_send_approved(live: bool = typer.Option(False, "--live", help="Use real Gmail API (requires CAREER_OS_DRY_RUN=false)")) -> None:
    """Send approved drafts (defaults to dry-run)."""
    _, orch = _build_orchestrator(live=live)
    res = orch.send_approved_batch()
    typer.echo(f"Send result: {res}")


@app.command("stop")
def cmd_stop(reason: str = "Manual CLI stop") -> None:
    """Activate the emergency STOP kill switch."""
    settings = get_settings()
    db = Database(settings.db_path)
    db.set_kill_switch(True, reason=reason, actor="cli_user")
    typer.echo("Kill switch ACTIVATED.")


@app.command("resume")
def cmd_resume() -> None:
    """Clear the emergency STOP kill switch."""
    settings = get_settings()
    db = Database(settings.db_path)
    db.set_kill_switch(False, reason="Manual CLI resume", actor="cli_user")
    typer.echo("Kill switch CLEARED.")


@app.command("draft-x")
def cmd_draft_x(
    name: str = typer.Option(..., help="Recipient name"),
    company: str = typer.Option(..., help="Company name"),
    topic: str = typer.Option(..., help="Hiring post or role"),
    reply: bool = typer.Option(False, "--reply", help="Format as public reply instead of DM"),
) -> None:
    """Draft an X (Twitter) message for manual sending."""
    settings = get_settings()
    profile = load_profile(settings.profile_path)
    typer.echo(draft_x_message(name, company, topic, profile, is_public_reply=reply))


@app.command("telegram-bot")
def cmd_telegram_bot() -> None:
    """Run the Telegram approval bot."""
    settings = get_settings()
    db = Database(settings.db_path)
    tg_app = build_telegram_app(settings, db)
    typer.echo("Starting Telegram bot...")
    tg_app.run_polling()


if __name__ == "__main__":
    app()
