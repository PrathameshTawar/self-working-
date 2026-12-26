"""Deterministic Fact-Checker pass against canonical profile.yaml."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# Known high-risk tech, company, and credential terms that must be backed by profile.yaml
# (unless referring to the recipient's own company).
SENSITIVE_CLAIM_TERMS = [
    "google", "meta", "facebook", "amazon", "apple", "netflix", "microsoft",
    "openai", "anthropic", "deepmind", "nvidia", "stripe", "uber", "airbnb",
    "stanford", "mit", "harvard", "berkeley", "cmu", "iit", "nit", "bits",
    "phd", "ph.d", "master's", "masters", "mba", "b.tech",
    "kubernetes", "k8s", "rust", "golang", "scala", "ruby", "rails",
    "pytorch", "tensorflow", "jax", "cuda", "triton", "vllm",
    "terraform", "ansible", "kafka", "spark", "flink", "snowflake", "databricks",
    "react", "next.js", "typescript", "graphql", "grpc",
    "yc", "y combinator", "techstars", "sequoia", "a16z",
    "ex-google", "ex-meta", "ex-amazon", "ex-openai", "ex-microsoft",
    "staff engineer", "principal engineer", "vp of engineering", "cto",
    "10x", "patented", "published in neurips", "icml", "cvpr", "acl",
]

PLACEHOLDER_PATTERNS = [
    re.compile(r"\[[a-zA-Z0-9_ ]{2,30}\]"),
    re.compile(r"\{[a-zA-Z0-9_ ]{2,30}\}"),
    re.compile(r"\{\{[a-zA-Z0-9_ ]{2,30}\}\}"),
    re.compile(r"\bTBD\b|\bTODO\b"),
]

YEARS_PATTERN = re.compile(r"\b(\d+)\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)
URL_PATTERN = re.compile(r"(?:https?://|github\.com/)[^\s<>\"')]+", re.IGNORECASE)


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    reasons: list[str]


def load_profile(profile_path: Path) -> dict[str, Any]:
    data = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid profile YAML at {profile_path}")
    return data


def _profile_searchable_text(profile: dict[str, Any]) -> str:
    """Flatten verified profile sections (excluding forbidden_claims) into lowercase text."""
    safe_copy = {k: v for k, v in profile.items() if k != "forbidden_claims"}
    return yaml.safe_dump(safe_copy).lower()


def _allowed_urls(profile: dict[str, Any]) -> set[str]:
    cand = profile.get("candidate", {})
    urls = set()
    for key in ("github", "linkedin", "website", "portfolio"):
        val = str(cand.get(key, "") or "").strip().lower().rstrip("/")
        if val:
            urls.add(val)
            urls.add(val.replace("https://", "").replace("http://", ""))
    return urls


def check_draft(
    subject: str,
    body: str,
    profile: dict[str, Any],
    channel: str = "email",
    recipient_company: str = "",
) -> CheckResult:
    """Verify a draft against profile.yaml. Any unverified claim or missing guard fails."""
    reasons: list[str] = []
    full_text = f"{subject}\n{body}".strip()
    lower_text = full_text.lower()
    profile_text = _profile_searchable_text(profile)

    if channel == "email" and not subject.strip():
        reasons.append("empty_subject")
    if len(body.strip()) < 30:
        reasons.append("body_too_short")

    # 1. Unfilled template placeholders
    for pat in PLACEHOLDER_PATTERNS:
        match = pat.search(full_text)
        if match:
            reasons.append(f"unfilled_placeholder:{match.group(0)}")

    # 2. Forbidden claims from profile.yaml
    for claim in profile.get("forbidden_claims", []):
        c_str = str(claim).strip().lower()
        if c_str and re.search(rf"\b{re.escape(c_str)}\b", lower_text):
            reasons.append(f"forbidden_claim:{claim}")

    # 3. Years of experience claims must appear verbatim in profile.yaml
    for m in YEARS_PATTERN.finditer(lower_text):
        phrase = m.group(0)
        if phrase not in profile_text:
            reasons.append(f"unverified_years_claim:{phrase}")

    # 4. Sensitive tech/company/credential terms must be in profile.yaml or recipient_company
    rec_comp_lower = recipient_company.strip().lower()
    for term in SENSITIVE_CLAIM_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", lower_text):
            in_profile = term in profile_text
            in_recipient = bool(rec_comp_lower and term in rec_comp_lower)
            if not in_profile and not in_recipient:
                reasons.append(f"unverified_claim:{term}")

    # 5. URLs must belong to candidate's verified profile URLs
    allowed_urls = _allowed_urls(profile)
    for url_match in URL_PATTERN.finditer(full_text):
        url_norm = url_match.group(0).lower().rstrip(".,;:")
        url_no_scheme = url_norm.replace("https://", "").replace("http://", "")
        if url_norm not in allowed_urls and url_no_scheme not in allowed_urls:
            reasons.append(f"unverified_url:{url_match.group(0)}")

    # 6. Cold emails must include a plain opt-out line
    if channel == "email":
        has_opt_out = any(
            marker in lower_text
            for marker in (
                "opt out",
                "opt-out",
                "reply stop",
                "reply 'stop'",
                "unsubscribe",
                "not follow up",
                "won't follow up",
                "prefer i don't",
            )
        )
        if not has_opt_out:
            reasons.append("missing_opt_out_line")

    return CheckResult(passed=len(reasons) == 0, reasons=reasons)
