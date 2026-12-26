"""Interview Preparation Engine: company brief, question set, and daily drill."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel


class InterviewPrepPacket(BaseModel):
    company: str
    role: str
    company_brief: str
    technical_questions: list[str]
    system_design_prompts: list[str]
    daily_drill: list[str]


def build_interview_prep(
    company: str,
    role: str,
    description: str,
    profile: dict[str, Any],
) -> InterviewPrepPacket:
    """Build a structured interview prep packet grounded in profile.yaml and the role."""
    skills = [str(s) for s in profile.get("verified_skills", [])]
    desc_lower = description.lower()
    focus_skills = [s for s in skills if s.lower() in desc_lower] or skills[:4]

    company_brief = (
        f"Target: {role} at {company}. "
        f"Focus on your verified experience at Gigze (agentic systems, RAG, LangGraph, FastAPI, AWS) "
        f"and Wells Fargo (backend software engineering). Key overlapping areas: {', '.join(focus_skills)}."
    )

    technical_questions = [
        f"Walk through a production {focus_skills[0]} architecture you built at Gigze and how you handled failures.",
        "How do you prevent hallucinations and validate structured outputs in multi-step LangGraph workflows?",
        "Explain how you design idempotent FastAPI endpoints and PostgreSQL transactions for external side effects.",
        "How do you evaluate RAG retrieval quality (precision/recall) and latency in production?",
        "Describe a challenging backend reliability bug from Wells Fargo or Gigze and how you added regression tests.",
    ]

    system_design_prompts = [
        f"Design a reliable, human-in-the-loop AI agent platform for {company} with auditability and circuit breakers.",
        "Design a distributed document ingestion and hybrid-search RAG pipeline on AWS.",
    ]

    daily_drill = [
        "15 min: Explain your Gigze agentic/RAG architecture out loud in 3 minutes (STAR + metrics).",
        "20 min: Implement an idempotent state-machine API endpoint with SQLAlchemy + pytest.",
        "15 min: Practice 1 system design trade-off (PostgreSQL vs Redis, retries vs reconciliation).",
    ]

    return InterviewPrepPacket(
        company=company,
        role=role,
        company_brief=company_brief,
        technical_questions=technical_questions,
        system_design_prompts=system_design_prompts,
        daily_drill=daily_drill,
    )
