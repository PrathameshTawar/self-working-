"""FastAPI dependencies: DB sessions, Bearer auth, and audit logging."""

from __future__ import annotations

import json
from typing import Any
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from career_os.models import AuditEventRecord, SystemStateRecord


def get_db(request: Request):
    factory = request.app.state.session_factory
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def require_auth(
    request: Request,
    authorization: str | None = Header(default=None),
) -> str:
    expected = request.app.state.api_token
    if not expected:
        return "dev-user"
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token",
        )
    provided = authorization.removeprefix("Bearer ").strip()
    if provided != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API token",
        )
    return "authenticated-user"


def record_audit(
    db: Session,
    event_type: str,
    actor: str,
    entity_type: str = "",
    entity_id: str | int = "",
    payload: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEventRecord(
            event_type=event_type,
            actor=actor,
            entity_type=entity_type,
            entity_id=str(entity_id),
            payload_json=json.dumps(payload or {}),
        )
    )


def get_kill_switch(db: Session) -> tuple[bool, str]:
    ks = db.get(SystemStateRecord, "kill_switch")
    reason = db.get(SystemStateRecord, "paused_reason")
    return (ks is not None and ks.value == "1"), (reason.value if reason else "")


def set_kill_switch(db: Session, active: bool, reason: str, actor: str) -> None:
    val = "1" if active else "0"
    for key, v in (("kill_switch", val), ("paused_reason", reason)):
        row = db.get(SystemStateRecord, key)
        if row is None:
            db.add(SystemStateRecord(key=key, value=v))
        else:
            row.value = v
    record_audit(
        db,
        event_type="kill_switch_updated",
        actor=actor,
        entity_type="system_kv",
        entity_id="kill_switch",
        payload={"active": active, "reason": reason},
    )
