"""Explicit workflow state machines enforcing valid transitions."""

from __future__ import annotations

OPPORTUNITY_TRANSITIONS: dict[str, set[str]] = {
    "DISCOVERED": {"VERIFIED", "FAILED"},
    "VERIFIED": {"RANKED", "FAILED"},
    "RANKED": {"PREPARED", "FAILED"},
    "PREPARED": {"APPROVED", "FAILED"},
    "APPROVED": {"SUBMITTING", "FAILED"},
    "SUBMITTING": {"SUBMITTED", "FAILED", "UNKNOWN"},
    "UNKNOWN": {"SUBMITTED", "APPROVED", "FAILED"},
    "SUBMITTED": set(),
    "FAILED": set(),
}

EMAIL_TRANSITIONS: dict[str, set[str]] = {
    "DRAFT": {"APPROVED", "FAILED"},
    "APPROVED": {"QUEUED", "SENDING", "FAILED"},
    "QUEUED": {"SENDING", "FAILED"},
    "SENDING": {"ACCEPTED", "DELIVERED", "BOUNCED", "UNKNOWN", "FAILED"},
    "ACCEPTED": {"DELIVERED", "BOUNCED", "UNKNOWN"},
    "UNKNOWN": {"DELIVERED", "BOUNCED", "APPROVED", "FAILED"},
    "DELIVERED": set(),
    "BOUNCED": set(),
    "FAILED": set(),
}


class InvalidStateTransition(ValueError):
    """Raised when an operation attempts an illegal state jump."""


def validate_transition(
    transitions: dict[str, set[str]], current: str, target: str
) -> None:
    allowed = transitions.get(current, set())
    if target not in allowed:
        raise InvalidStateTransition(
            f"Illegal state transition: {current} -> {target} (allowed: {sorted(allowed)})"
        )
