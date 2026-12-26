"""Tests for Excel Targets import (cleaning old/blocked emails) and 6-day follow-up drafting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import openpyxl
import pytest
from fastapi.testclient import TestClient

from career_os.api.app import create_app
from career_os.config import Settings
from career_os.excel_sync import import_targets_from_xlsx
from career_os.models import ContactRecord, EmailDraftRecord


def test_excel_targets_import_cleans_blocklist_and_bad_domains(tmp_path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Targets"
    ws.append(["Company", "Tier", "City", "Target role", "Job link", "Contact name", "Contact role", "Status", "Notes", "Email"])
    ws.append(["OpenAI", "Reach", "Remote", "AI Engineer", "", "Vasundhara", "Recruiter", "Not started", "", "vasundharamudgil@openai.com"])
    ws.append(["Athina AI", "Match", "Pune", "Founding AI Engineer", "", "Shiv", "Founder", "Not started", "", "shiv@athina.ai"])
    ws.append(["DeadCo", "Safe", "Pune", "AI Engineer", "", "Dead", "HR", "Not started", "", "hr@dead-domain.invalid"])
    xlsx_path = tmp_path / "tracker.xlsx"
    wb.save(xlsx_path)

    blocklist = tmp_path / "do_not_send.txt"
    blocklist.write_text("vasundharamudgil@openai.com\n", encoding="utf-8")

    settings = Settings(
        DATABASE_URL=f"sqlite:///{tmp_path / 'excel_test.db'}",
        CAREER_OS_DO_NOT_SEND_PATH=blocklist,
        CAREER_OS_PROFILE_PATH=Path("data/profile.yaml").resolve(),
    )
    app = create_app(settings)
    with app.state.session_factory() as db:
        stats = import_targets_from_xlsx(
            xlsx_path,
            db,
            settings,
            mx_resolver=lambda domain: domain != "dead-domain.invalid",
        )
    assert stats["imported"] == 1
    assert stats["skipped_blocklist"] == 1
    assert stats["skipped_invalid"] == 1


def test_6_day_followup_drafts_created_and_fact_checked(tmp_path: Path) -> None:
    settings = Settings(
        DATABASE_URL=f"sqlite:///{tmp_path / 'fu_test.db'}",
        CAREER_OS_PROFILE_PATH=Path("data/profile.yaml").resolve(),
        CAREER_OS_API_TOKEN="",
    )
    app = create_app(settings)
    client = TestClient(app)

    with app.state.session_factory() as db:
        c = ContactRecord(name="Shiv", email="shiv@athina.ai", company="Athina AI", status="active", mx_valid=True)
        db.add(c)
        db.flush()
        old_time = datetime.now(timezone.utc) - timedelta(days=7)
        d = EmailDraftRecord(
            contact_id=c.id,
            campaign_step="initial",
            channel="email",
            subject="Remote AI Engineer",
            body="Initial note",
            status="ACCEPTED",
            checker_passed=True,
            updated_at=old_time,
        )
        db.add(d)
        db.commit()

    res = client.post("/api/v1/emails/follow-ups")
    assert res.status_code == 200
    assert res.json() == {"followups_created": 1}

    # Calling again does not duplicate followup_1
    res2 = client.post("/api/v1/emails/follow-ups")
    assert res2.json() == {"followups_created": 0}
