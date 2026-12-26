"""Milestone 5 tests: Budget controller, daily digest, and APScheduler setup."""

from __future__ import annotations

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from career_os.api.app import create_app
from career_os.config import Settings
from career_os.scheduler import create_scheduler


@pytest.fixture()
def client(tmp_path: Path):
    settings = Settings(
        DATABASE_URL=f"sqlite:///{tmp_path / 'm5_test.db'}",
        CAREER_OS_PROFILE_PATH=Path("data/profile.yaml").resolve(),
        CAREER_OS_MONTHLY_BUDGET_USD=5.0,
        CAREER_OS_API_TOKEN="",
    )
    return TestClient(create_app(settings))


def test_budget_controller_trips_kill_switch_on_exceed(client: TestClient) -> None:
    r0 = client.get("/api/v1/system/budget")
    assert r0.status_code == 200
    assert r0.json()["monthly_spend_usd"] == 0.0
    assert r0.json()["remaining_usd"] == 5.0

    # Record $2.50 -> OK
    r1 = client.post("/api/v1/system/budget/record", params={"cost_usd": 2.50})
    assert r1.status_code == 200
    assert r1.json()["monthly_spend_usd"] == 2.50

    # Record $3.00 -> total $5.50 > $5.00 -> 429 and kill switch activated
    r2 = client.post("/api/v1/system/budget/record", params={"cost_usd": 3.00})
    assert r2.status_code == 429

    status = client.get("/api/v1/system/status").json()
    assert status["kill_switch"] is True
    assert "budget exceeded" in status["paused_reason"].lower()


def test_daily_digest_and_scheduler(client: TestClient) -> None:
    client.post(
        "/api/v1/opportunities/ingest",
        json=[
            {
                "source": "greenhouse",
                "external_id": "gh-999",
                "title": "AI Engineer",
                "company": "PuneStartup",
                "location": "Pune, Maharashtra",
                "description": "LangGraph, RAG, FastAPI, AWS",
                "compensation_lpa": 65.0,
            }
        ],
    )
    digest = client.get("/api/v1/reports/daily-digest").json()
    assert digest["emails"]["daily_cap"] == 15
    assert len(digest["top_opportunities"]) == 1
    assert digest["top_opportunities"][0]["company"] == "PuneStartup"

    sched = create_scheduler(lambda: None)
    assert sched.get_job("career_os_heartbeat") is not None
