"""Outreach email drafter using verified profile facts and confirmed user feedback."""

from __future__ import annotations

import json
from typing import Any

from openai import OpenAI

from career_os.config import Settings


OPT_OUT_LINE = "If this isn't relevant right now, just reply 'stop' to opt out and I won't follow up."


def _template_draft(
    contact: dict[str, Any],
    profile: dict[str, Any],
) -> tuple[str, str]:
    """Deterministic fallback draft using only verified facts from profile.yaml."""
    cand = profile.get("candidate", {})
    name = contact.get("name") or "there"
    company = contact.get("company") or "your team"
    contact_type = contact.get("contact_type", "recruiter")
    github = cand.get("github", "https://github.com/PrathameshTawar")
    cand_name = cand.get("preferred_name") or cand.get("name") or "Prathamesh"

    if contact_type == "founder":
        subject = f"Remote AI Engineer (LangGraph / RAG) — {company}"
        body = (
            f"Hi {name},\n\n"
            f"I'm {cand_name}, an AI Engineer at Gigze building agentic systems and RAG pipelines "
            f"(LangGraph, FastAPI, AWS), and previously a Software Engineer at Wells Fargo.\n\n"
            f"I'm looking for a full-time remote AI engineering role with a fast-moving startup like {company}. "
            f"Are you currently hiring remotely from India?\n\n"
            f"Code: {github}\n\n"
            f"Best,\n{cand_name}\n\n"
            f"{OPT_OUT_LINE}"
        )
    else:
        subject = f"AI Engineer (LangGraph, FastAPI, AWS) — Remote roles at {company}"
        body = (
            f"Hi {name},\n\n"
            f"I'm {cand_name}, currently an AI Engineer at Gigze working on agentic systems and RAG "
            f"(LangGraph, FastAPI, AWS), and previously a Software Engineer at Wells Fargo.\n\n"
            f"I'm exploring full-time remote AI engineering roles open to candidates in India. "
            f"If {company} has an opening that fits, I'd love to share my resume.\n\n"
            f"Work: {github}\n\n"
            f"Best,\n{cand_name}\n\n"
            f"{OPT_OUT_LINE}"
        )
    return subject, body


def generate_email_draft(
    contact: dict[str, Any],
    profile: dict[str, Any],
    feedback_examples: list[dict[str, Any]],
    settings: Settings,
) -> tuple[str, str]:
    """Generate a personalized email draft. Falls back to verified template if no API key."""
    if not settings.openai_api_key:
        return _template_draft(contact, profile)

    examples_block = ""
    if feedback_examples:
        formatted = []
        for ex in feedback_examples[:5]:
            formatted.append(
                f"- Reason: {ex['reason']}\n  Avoid: {ex['original_body'][:180]}\n  Prefer: {ex['edited_body'][:180]}"
            )
        examples_block = "\nConfirmed user feedback to follow:\n" + "\n".join(formatted)

    system_prompt = (
        "You write concise, honest cold outreach emails for a job seeker.\n"
        "STRICT RULES:\n"
        "1. Use ONLY facts present in the provided profile JSON. Never invent skills, companies, years, or links.\n"
        "2. Never pitch internships; pitch full-time remote AI engineering roles.\n"
        "3. Include this exact opt-out line at the end: " + OPT_OUT_LINE + "\n"
        "4. Return valid JSON with keys 'subject' and 'body' only."
    )
    user_prompt = json.dumps(
        {
            "profile": profile,
            "contact": {
                "name": contact.get("name", ""),
                "company": contact.get("company", ""),
                "role": contact.get("role", ""),
                "contact_type": contact.get("contact_type", "recruiter"),
                "notes": contact.get("notes", ""),
            },
            "feedback": examples_block,
        }
    )

    client = OpenAI(api_key=settings.openai_api_key, base_url=settings.openai_base_url)
    resp = client.chat.completions.create(
        model=settings.model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.3,
    )
    content = resp.choices[0].message.content or "{}"
    parsed = json.loads(content)
    subject = str(parsed.get("subject") or "").strip()
    body = str(parsed.get("body") or "").strip()
    if not subject or not body:
        return _template_draft(contact, profile)
    return subject, body
