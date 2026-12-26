"""Manual-send X (Twitter) outreach drafter (never automates X)."""

from __future__ import annotations

from typing import Any


def draft_x_message(
    recipient_name: str,
    company: str,
    role_or_topic: str,
    profile: dict[str, Any],
    is_public_reply: bool = False,
) -> str:
    """Create a short X DM or public reply for the user to copy and send manually."""
    cand = profile.get("candidate", {})
    github = cand.get("github", "https://github.com/PrathameshTawar")
    name = recipient_name.strip() or "there"
    comp = company.strip() or "your team"
    topic = role_or_topic.strip() or "your AI engineering role"

    if is_public_reply:
        return (
            f"Hi {name}, saw your post about {topic} at {comp}. "
            f"I'm an AI Engineer at Gigze (LangGraph, RAG, FastAPI, AWS; prev SWE at Wells Fargo). "
            f"Is this open to remote from India? Work: {github}"
        )
    return (
        f"Hi {name}, saw your post on {topic} at {comp}. "
        f"I build agentic systems & RAG at Gigze (LangGraph, FastAPI, AWS), previously SWE at Wells Fargo. "
        f"Open to chatting about full-time remote AI engineering roles from India? {github}"
    )
