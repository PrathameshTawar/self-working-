"""Milestone 1 integration tests: FastAPI, SQLAlchemy, state machines, approvals, kill switch, auth."""

from __future__ import annotations

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from career_os.api.app import create_app
from career_os.config import Settings


@pytest.fixture()
def client(tmp_path: Path):
    blocklist = tmp_path / "do_not_send.txt"
    blocklist.write_text("ketan.dev@gmail.com\n", encoding="utf-8")
    settings = Settings(
        DATABASE_URL=f"sqlite:///{tmp_path / 'm1_test.db'}",
        CAREER_OS_DO_NOT_SEND_PATH=blocklist,
        CAREER_OS_PROFILE_PATH=Path("data/profile.yaml").resolve(),
        CAREER_OS_API_TOKEN="",
    )
    app = create_app(settings)
    return TestClient(app)


def test_health_and_quality_metrics(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    qm = client.get("/api/v1/system/quality-metrics")
    assert qm.status_code == 200
    data = qm.json()
    assert data["approval_enforcement_pct"] == 100.0
    assert data["duplicate_actions_count"] == 0


def test_contacts_crud_blocklist_and_duplicate(client: TestClient) -> None:
    # Blocklisted email rejected
    r_bad = client.post("/api/v1/contacts", json={"name": "Ketan", "email": "ketan.dev@gmail.com"})
    assert r_bad.status_code == 400

    # Valid email created
    r_ok = client.post("/api/v1/contacts", json={"name": "Shiv", "email": "shiv@athina.ai", "company": "Athina AI"})
    assert r_ok.status_code == 201
    assert r_ok.json()["email"] == "shiv@athina.ai"

    # Duplicate email rejected
    r_dup = client.post("/api/v1/contacts", json={"name": "Shiv 2", "email": "shiv@athina.ai"})
    assert r_dup.status_code == 409


def test_opportunity_state_machine_and_dedup(client: TestClient) -> None:
    payload = {
        "source": "greenhouse",
        "external_id": "gh-12345",
        "title": "Founding AI Engineer",
        "company": "PuneAI",
        "location": "Pune, Maharashtra",
        "location_tier": "pune",
        "compensation_lpa": 65.0,
        "fit_score": 94.5,
    }
    r1 = client.post("/api/v1/opportunities", json=payload)
    assert r1.status_code == 201
    opp_id = r1.json()["id"]
    assert r1.json()["status"] == "DISCOVERED"

    # Duplicate rejected
    r_dup = client.post("/api/v1/opportunities", json=payload)
    assert r_dup.status_code == 409

    # Illegal jump DISCOVERED -> SUBMITTED must be rejected
    r_illegal = client.post(
        f"/api/v1/opportunities/{opp_id}/transition",
        json={"target_status": "SUBMITTED"},
    )
    assert r_illegal.status_code == 400

    # Valid progression DISCOVERED -> VERIFIED -> RANKED
    r_v = client.post(f"/api/v1/opportunities/{opp_id}/transition", json={"target_status": "VERIFIED"})
    assert r_v.status_code == 200
    assert r_v.json()["status"] == "VERIFIED"

    r_r = client.post(f"/api/v1/opportunities/{opp_id}/transition", json={"target_status": "RANKED"})
    assert r_r.status_code == 200
    assert r_r.json()["status"] == "RANKED"


def test_approval_engine_audit_and_kill_switch(client: TestClient) -> None:
    r_app = client.post(
        "/api/v1/approvals",
        json={"entity_type": "opportunity", "entity_id": 1, "title": "Submit PuneAI", "summary": "Fit 94.5"},
    )
    assert r_app.status_code == 201
    app_id = r_app.json()["id"]

    # Activate emergency stop
    r_stop = client.post("/api/v1/system/stop", json={"reason": "Test stop"})
    assert r_stop.status_code == 200
    assert r_stop.json()["kill_switch"] is True

    # Approving while kill switch active is blocked (423 Locked)
    r_blocked = client.post(f"/api/v1/approvals/{app_id}/decide", json={"decision": "APPROVED"})
    assert r_blocked.status_code == 423

    # Resume and approve
    assert client.post("/api/v1/system/resume").status_code == 200
    r_dec = client.post(f"/api/v1/approvals/{app_id}/decide", json={"decision": "APPROVED", "reviewer": "pratham"})
    assert r_dec.status_code == 200
    assert r_dec.json()["status"] == "APPROVED"

    # Verify audit trail recorded events
    r_audit = client.get("/api/v1/audit")
    assert r_audit.status_code == 200
    event_types = {e["event_type"] for e in r_audit.json()}
    assert {"approval_requested", "kill_switch_updated", "approval_approved"}.issubset(event_types)


def test_api_token_auth_enforcement(tmp_path: Path) -> None:
    settings = Settings(
        DATABASE_URL=f"sqlite:///{tmp_path / 'auth_test.db'}",
        CAREER_OS_API_TOKEN="super-secret-token",
    )
    authed_client = TestClient(create_app(settings))

    assert authed_client.get("/api/v1/system/status").status_code == 401
    assert authed_client.get("/api/v1/system/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert authed_client.get("/api/v1/system/status", headers={"Authorization": "Bearer super-secret-token"}).status_code == 200
