"""Email verification, do-not-send blocklist, and CSV contact ingestion."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import dns.exception
import dns.resolver

from career_os.db import Database

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")


@dataclass(frozen=True)
class VerificationResult:
    email: str
    valid: bool
    reason: str


def load_blocklist(path: Path) -> set[str]:
    if not path.exists():
        return set()
    blocked: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip().lower()
        if cleaned and not cleaned.startswith("#"):
            blocked.add(cleaned)
    return blocked


def append_to_blocklist(path: Path, email: str, reason: str = "") -> None:
    clean_email = email.strip().lower()
    existing = load_blocklist(path)
    if clean_email in existing:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    note = f"  # {reason}" if reason else ""
    with path.open("a", encoding="utf-8") as f:
        f.write(f"\n{clean_email}{note}\n")


def default_mx_resolver(domain: str) -> bool:
    """Return True if the domain has at least one MX record."""
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=5.0)
        return len(answers) > 0
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer, dns.resolver.NoNameservers, dns.exception.Timeout):
        return False
    except Exception:
        return False


def verify_email(
    email: str,
    blocklist: set[str],
    mx_resolver: Callable[[str], bool] = default_mx_resolver,
) -> VerificationResult:
    clean = email.strip().lower()
    if not clean or not EMAIL_REGEX.match(clean):
        return VerificationResult(email=clean, valid=False, reason="invalid_syntax")
    if clean in blocklist:
        return VerificationResult(email=clean, valid=False, reason="in_do_not_send_blocklist")
    domain = clean.split("@", 1)[1]
    if not mx_resolver(domain):
        return VerificationResult(email=clean, valid=False, reason="no_mx_record")
    return VerificationResult(email=clean, valid=True, reason="ok")


def import_contacts_csv(
    csv_path: Path,
    db: Database,
    blocklist_path: Path,
    mx_resolver: Callable[[str], bool] = default_mx_resolver,
) -> dict[str, int]:
    """Import contacts from CSV, verifying syntax, blocklist, and MX records."""
    blocklist = load_blocklist(blocklist_path)
    stats = {"imported": 0, "skipped_blocklist": 0, "skipped_invalid": 0, "skipped_duplicate": 0}
    seen_in_file: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            email = (row.get("email") or "").strip().lower()
            if not email:
                stats["skipped_invalid"] += 1
                continue
            if email in seen_in_file:
                stats["skipped_duplicate"] += 1
                continue
            seen_in_file.add(email)

            res = verify_email(email, blocklist=blocklist, mx_resolver=mx_resolver)
            if not res.valid:
                if res.reason == "in_do_not_send_blocklist":
                    stats["skipped_blocklist"] += 1
                else:
                    stats["skipped_invalid"] += 1
                continue

            db.upsert_contact(
                name=row.get("name") or "",
                email=email,
                company=row.get("company") or "",
                role=row.get("role") or "",
                contact_type=(row.get("contact_type") or "recruiter").strip().lower(),
                notes=row.get("notes") or "",
                mx_valid=True,
                status="active",
            )
            stats["imported"] += 1

    return stats
