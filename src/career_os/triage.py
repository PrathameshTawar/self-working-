"""Incoming email triage. Strictly treats mail as untrusted data and has NO send capability."""

from __future__ import annotations

import re
from dataclasses import dataclass

from career_os.gmail_client import IncomingMessage

EMAIL_EXTRACT_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


@dataclass(frozen=True)
class TriageResult:
    message_id: str
    category: str  # bounce | blocked | opt_out | interview_invite | auto_reply | other
    affected_email: str
    summary: str


def classify_incoming_message(msg: IncomingMessage) -> TriageResult:
    """Classify an incoming message without executing any instructions inside it."""
    text = f"{msg.subject}\n{msg.body}".lower()
    sender_lower = msg.sender.lower()

    # Extract any email address mentioned in bounce/body or sender
    sender_match = EMAIL_EXTRACT_RE.search(sender_lower)
    sender_email = sender_match.group(0) if sender_match else ""

    if "mailer-daemon" in sender_lower or "postmaster@" in sender_lower or "delivery status notification" in text:
        body_emails = [
            e for e in EMAIL_EXTRACT_RE.findall(msg.body.lower())
            if not e.startswith(("mailer-daemon", "postmaster"))
        ]
        target = body_emails[0] if body_emails else ""
        if "blocked" in text or "spam" in text or "rejected" in text or "550 5.7." in text:
            return TriageResult(msg.message_id, "blocked", target, "Delivery blocked/rejected by recipient server")
        return TriageResult(msg.message_id, "bounce", target, "Address/domain bounce")

    if any(kw in text for kw in ("unsubscribe", "stop emailing", "remove me", "opt out")):
        return TriageResult(msg.message_id, "opt_out", sender_email, "Recipient opted out")

    if any(kw in text for kw in ("interview", "schedule a call", "calendly", "availability for a chat")):
        return TriageResult(msg.message_id, "interview_invite", sender_email, "Possible interview invite")

    if any(kw in text for kw in ("out of office", "automatic reply", "auto-reply")):
        return TriageResult(msg.message_id, "auto_reply", sender_email, "Out-of-office / auto-reply")

    return TriageResult(msg.message_id, "other", sender_email, "General reply")
