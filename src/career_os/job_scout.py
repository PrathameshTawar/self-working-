"""Public ATS job discovery (Greenhouse, Lever, Ashby), sanitization, and technical fit scoring."""

from __future__ import annotations

import html
import re
from typing import Any

import httpx
from pydantic import BaseModel

from career_os.ranking import classify_location_tier

HTML_TAG_RE = re.compile(r"<[^>]+>")
INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
    re.compile(r"send\s+(an?\s+)?email\s+to", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(api\s+key|secret|token)", re.IGNORECASE),
]


class DiscoveredJob(BaseModel):
    source: str
    external_id: str
    title: str
    company: str
    location: str
    location_tier: str
    url: str
    description: str
    injection_flagged: bool = False
    matched_skills: list[str] = []


def sanitize_job_text(raw_text: str) -> tuple[str, bool]:
    """Strip HTML and flag prompt-injection attempts; treat job text as untrusted data."""
    unescaped = html.unescape(raw_text or "")
    clean = HTML_TAG_RE.sub(" ", unescaped)
    clean = re.sub(r"\s+", " ", clean).strip()
    flagged = any(pat.search(clean) for pat in INJECTION_PATTERNS)
    return clean, flagged


def score_technical_suitability(title: str, description: str, profile: dict[str, Any]) -> tuple[float, list[str]]:
    """Deterministic, explainable skill & title match score (0-100) against profile.yaml."""
    text = f"{title} {description}".lower()
    verified_skills = [str(s) for s in profile.get("verified_skills", [])]
    matched = [s for s in verified_skills if s.lower() in text]

    # Base score from skill coverage + AI/Agentic title alignment
    skill_ratio = len(matched) / max(len(verified_skills), 1)
    title_lower = title.lower()
    title_bonus = 25.0 if any(k in title_lower for k in ("ai", "agent", "llm", "ml", "backend")) else 10.0
    score = min(100.0, round(35.0 + (skill_ratio * 45.0) + title_bonus, 2))
    return score, matched


def parse_greenhouse_jobs(company: str, payload: dict[str, Any]) -> list[DiscoveredJob]:
    jobs: list[DiscoveredJob] = []
    for item in payload.get("jobs", []):
        loc = str((item.get("location") or {}).get("name") or "")
        desc, flagged = sanitize_job_text(str(item.get("content") or ""))
        jobs.append(
            DiscoveredJob(
                source="greenhouse",
                external_id=str(item["id"]),
                title=str(item.get("title") or ""),
                company=company,
                location=loc,
                location_tier=classify_location_tier(loc, is_remote="remote" in loc.lower()),
                url=str(item.get("absolute_url") or ""),
                description=desc,
                injection_flagged=flagged,
            )
        )
    return jobs


def parse_lever_jobs(company: str, payload: list[dict[str, Any]]) -> list[DiscoveredJob]:
    jobs: list[DiscoveredJob] = []
    for item in payload:
        cats = item.get("categories") or {}
        loc = str(cats.get("location") or "")
        desc, flagged = sanitize_job_text(str(item.get("descriptionPlain") or item.get("description") or ""))
        jobs.append(
            DiscoveredJob(
                source="lever",
                external_id=str(item["id"]),
                title=str(item.get("text") or ""),
                company=company,
                location=loc,
                location_tier=classify_location_tier(loc, is_remote="remote" in loc.lower()),
                url=str(item.get("hostedUrl") or ""),
                description=desc,
                injection_flagged=flagged,
            )
        )
    return jobs


def parse_ashby_jobs(company: str, payload: dict[str, Any]) -> list[DiscoveredJob]:
    jobs: list[DiscoveredJob] = []
    for item in payload.get("jobs", []):
        loc = str(item.get("location") or "")
        is_remote = bool(item.get("isRemote")) or ("remote" in loc.lower())
        desc, flagged = sanitize_job_text(str(item.get("descriptionPlain") or item.get("descriptionHtml") or ""))
        jobs.append(
            DiscoveredJob(
                source="ashby",
                external_id=str(item["id"]),
                title=str(item.get("title") or ""),
                company=company,
                location=loc,
                location_tier=classify_location_tier(loc, is_remote=is_remote),
                url=str(item.get("jobUrl") or ""),
                description=desc,
                injection_flagged=flagged,
            )
        )
    return jobs


def fetch_greenhouse_board(board_token: str, company: str, client: httpx.Client | None = None) -> list[DiscoveredJob]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
    c = client or httpx.Client(timeout=15.0)
    resp = c.get(url)
    resp.raise_for_status()
    return parse_greenhouse_jobs(company, resp.json())


def fetch_lever_board(company_slug: str, company: str, client: httpx.Client | None = None) -> list[DiscoveredJob]:
    url = f"https://api.lever.co/v0/postings/{company_slug}?mode=json"
    c = client or httpx.Client(timeout=15.0)
    resp = c.get(url)
    resp.raise_for_status()
    return parse_lever_jobs(company, resp.json())


def fetch_ashby_board(board_name: str, company: str, client: httpx.Client | None = None) -> list[DiscoveredJob]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{board_name}"
    c = client or httpx.Client(timeout=15.0)
    resp = c.get(url)
    resp.raise_for_status()
    return parse_ashby_jobs(company, resp.json())
