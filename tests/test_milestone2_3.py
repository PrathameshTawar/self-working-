"""Milestone 2 (Email Intelligence) & Milestone 3 (Pune-first Ranking + Relocation) tests."""

from __future__ import annotations

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from career_os.api.app import create_app
from career_os.config import Settings
from career_os.ranking import classify_location_tier, score_opportunity


@pytest.fixture()
def client(tmp_path: Path):
    blocklist = tmp_path / "do_not_send.txt"
    blocklist.write_text("ketan.dev@gmail.com\n", encoding="utf-8")
    settings = Settings(
        DATABASE_URL=f"sqlite:///{tmp_path / 'm2_3_test.db'}",
        CAREER_OS_DO_NOT_SEND_PATH=blocklist,
        CAREER_OS_PROFILE_PATH=Path("data/profile.yaml").resolve(),
        CAREER_OS_API_TOKEN="",
    )
    return TestClient(create_app(settings))


def test_email_intelligence_end_to_end(client: TestClient) -> None:
    # 1. Create a verified contact
    r_c = client.post(
        "/api/v1/contacts",
        json={"name": "Shiv", "email": "shiv@athina.ai", "company": "Athina AI", "contact_type": "founder"},
    )
    assert r_c.status_code == 201

    # 2. Prepare outreach -> runs Fact-Checker and creates ApprovalRecord
    r_prep = client.post("/api/v1/emails/prepare")
    assert r_prep.status_code == 200
    assert r_prep.json() == {"created": 1, "passed_check": 1, "rejected_check": 0}

    # Calling prepare again does NOT create a duplicate draft
    r_prep2 = client.post("/api/v1/emails/prepare")
    assert r_prep2.json()["created"] == 0

    # 3. Before approval, send-approved sends 0
    r_send_before = client.post("/api/v1/emails/send-approved")
    assert r_send_before.json()["sent"] == 0

    # 4. Approve via Approval Engine -> transitions draft DRAFT -> APPROVED
    approvals = client.get("/api/v1/approvals?status_filter=PENDING").json()
    assert len(approvals) == 1
    app_id = approvals[0]["id"]
    assert client.post(f"/api/v1/approvals/{app_id}/decide", json={"decision": "APPROVED"}).status_code == 200

    # 5. Send approved -> transitions APPROVED -> SENDING -> ACCEPTED
    r_send = client.post("/api/v1/emails/send-approved")
    assert r_send.status_code == 200
    assert r_send.json()["sent"] == 1

    emails = client.get("/api/v1/emails").json()
    assert emails[0]["status"] == "ACCEPTED"
    assert emails[0]["provider_message_id"].startswith("dryrun-")


def test_pune_first_ranking_and_relocation_intelligence(client: TestClient) -> None:
    # Location tier classification
    assert classify_location_tier("Pune, Maharashtra") == "pune"
    assert classify_location_tier("Bengaluru, India") == "other_indian_cities"
    assert classify_location_tier("Remote - India eligible", is_remote=True, india_remote_eligible=True) == "international_remote_india"
    assert classify_location_tier("San Francisco, CA", is_remote=False) == "international_relocation"

    # Equal comp & fit: Pune must beat Bengaluru
    pune_score = score_opportunity(
        technical_suitability=85.0,
        compensation_lpa=45.0,
        company_and_growth=80.0,
        location="Pune, Maharashtra",
    )
    blr_score = score_opportunity(
        technical_suitability=85.0,
        compensation_lpa=45.0,
        company_and_growth=80.0,
        location="Bengaluru, India",
    )
    assert pune_score.total_score > blr_score.total_score
    assert pune_score.relocation.relocation_required is False
    assert blr_score.relocation.relocation_required is True
    assert pune_score.relocation.expected_annual_net_savings_inr > blr_score.relocation.expected_annual_net_savings_inr

    # Much stronger Bengaluru role (₹65 LPA, 95 tech fit) beats mediocre Pune role (₹20 LPA, 60 tech fit)
    strong_blr = score_opportunity(
        technical_suitability=95.0,
        compensation_lpa=65.0,
        company_and_growth=90.0,
        location="Bengaluru, India",
    )
    weak_pune = score_opportunity(
        technical_suitability=60.0,
        compensation_lpa=20.0,
        company_and_growth=60.0,
        location="Pune, Maharashtra",
    )
    assert strong_blr.total_score > weak_pune.total_score

    # End-to-end API ranking endpoint
    r_opp = client.post(
        "/api/v1/opportunities",
        json={
            "source": "ashby",
            "external_id": "ashby-99",
            "title": "Senior AI Engineer",
            "company": "PuneLabs",
            "location": "Pune, Maharashtra",
            "location_tier": "pune",
            "compensation_lpa": 65.0,
        },
    )
    opp_id = r_opp.json()["id"]
    r_rank = client.post(
        f"/api/v1/opportunities/{opp_id}/rank",
        json={"technical_suitability": 92.0, "company_and_growth": 88.0},
    )
    assert r_rank.status_code == 200
    body = r_rank.json()
    assert body["status"] == "RANKED"
    assert body["ranking"]["location_score"] == 100.0
    assert body["ranking"]["total_score"] > 90.0
