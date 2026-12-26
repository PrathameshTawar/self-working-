"""SQLite persistence layer with strict state transitions and audit logging."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def utc_today_prefix() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    company TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT '',
    contact_type TEXT NOT NULL DEFAULT 'recruiter',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'bounced', 'blocked', 'replied', 'opted_out')),
    mx_valid INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    campaign_step TEXT NOT NULL DEFAULT 'initial',
    channel TEXT NOT NULL DEFAULT 'email' CHECK (channel IN ('email', 'x')),
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_check'
        CHECK (status IN (
            'pending_check',
            'rejected_by_checker',
            'pending_approval',
            'approved',
            'sending',
            'sent',
            'failed',
            'rejected_by_user'
        )),
    checker_notes TEXT NOT NULL DEFAULT '',
    user_feedback TEXT NOT NULL DEFAULT '',
    gmail_message_id TEXT NOT NULL DEFAULT '',
    sending_started_at TEXT NOT NULL DEFAULT '',
    sent_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(contact_id, campaign_step, channel)
);

CREATE TABLE IF NOT EXISTS feedback_examples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER REFERENCES drafts(id) ON DELETE SET NULL,
    original_body TEXT NOT NULL,
    edited_body TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL,
    confirmed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS system_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    entity_type TEXT NOT NULL DEFAULT '',
    entity_id TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""


class Database:
    """Thin, deterministic SQLite wrapper enforcing invariants and audit logs."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def log_event(
        self,
        conn: sqlite3.Connection,
        event_type: str,
        actor: str,
        entity_type: str = "",
        entity_id: str | int = "",
        payload: dict[str, Any] | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO events (event_type, actor, entity_type, entity_id, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                event_type,
                actor,
                entity_type,
                str(entity_id),
                json.dumps(payload or {}),
                utc_now_iso(),
            ),
        )

    # --- System state & kill switch ---

    def set_state(self, key: str, value: str, actor: str = "system") -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO system_state (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
            self.log_event(conn, "state_updated", actor, "system_state", key, {"value": value})

    def get_state(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM system_state WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def is_stopped(self) -> bool:
        return self.get_state("kill_switch", "0") == "1"

    def set_kill_switch(self, active: bool, reason: str = "", actor: str = "user") -> None:
        self.set_state("kill_switch", "1" if active else "0", actor=actor)
        if reason:
            self.set_state("paused_reason", reason, actor=actor)

    def record_heartbeat(self, job_name: str = "orchestrator") -> None:
        self.set_state(f"heartbeat:{job_name}", utc_now_iso(), actor=job_name)

    def get_heartbeat(self, job_name: str = "orchestrator") -> str:
        return self.get_state(f"heartbeat:{job_name}", "")

    # --- Contacts ---

    def upsert_contact(
        self,
        name: str,
        email: str,
        company: str = "",
        role: str = "",
        contact_type: str = "recruiter",
        notes: str = "",
        mx_valid: bool = False,
        status: str = "active",
    ) -> int:
        now = utc_now_iso()
        clean_email = email.strip().lower()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO contacts (name, email, company, role, contact_type, notes, status, mx_valid, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    name = CASE WHEN excluded.name != '' THEN excluded.name ELSE contacts.name END,
                    company = CASE WHEN excluded.company != '' THEN excluded.company ELSE contacts.company END,
                    role = CASE WHEN excluded.role != '' THEN excluded.role ELSE contacts.role END,
                    contact_type = excluded.contact_type,
                    notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE contacts.notes END,
                    mx_valid = excluded.mx_valid,
                    updated_at = excluded.updated_at
                """,
                (name.strip(), clean_email, company.strip(), role.strip(), contact_type, notes.strip(), status, int(mx_valid), now, now),
            )
            row = conn.execute("SELECT id FROM contacts WHERE email = ?", (clean_email,)).fetchone()
            return int(row["id"])

    def mark_contact_status(self, email: str, status: str, actor: str = "orchestrator", reason: str = "") -> None:
        now = utc_now_iso()
        clean_email = email.strip().lower()
        with self.connect() as conn:
            conn.execute(
                "UPDATE contacts SET status = ?, updated_at = ? WHERE email = ?",
                (status, now, clean_email),
            )
            self.log_event(
                conn,
                f"contact_{status}",
                actor,
                "contact",
                clean_email,
                {"reason": reason},
            )

    def get_contact_by_id(self, contact_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
            return dict(row) if row else None

    def list_active_contacts_without_draft(self, campaign_step: str = "initial", channel: str = "email") -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT c.* FROM contacts c
                WHERE c.status = 'active' AND c.mx_valid = 1
                AND NOT EXISTS (
                    SELECT 1 FROM drafts d
                    WHERE d.contact_id = c.id AND d.campaign_step = ? AND d.channel = ?
                )
                ORDER BY c.id ASC
                """,
                (campaign_step, channel),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Drafts & Sending State Machine ---

    def create_draft(
        self,
        contact_id: int,
        subject: str,
        body: str,
        campaign_step: str = "initial",
        channel: str = "email",
    ) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO drafts (contact_id, campaign_step, channel, subject, body, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'pending_check', ?, ?)
                """,
                (contact_id, campaign_step, channel, subject, body, now, now),
            )
            draft_id = int(cur.lastrowid)
            self.log_event(conn, "draft_created", "drafter", "draft", draft_id, {"contact_id": contact_id, "step": campaign_step})
            return draft_id

    def update_draft_check(self, draft_id: int, passed: bool, notes: str = "") -> None:
        new_status = "pending_approval" if passed else "rejected_by_checker"
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                "UPDATE drafts SET status = ?, checker_notes = ?, updated_at = ? WHERE id = ?",
                (new_status, notes, now, draft_id),
            )
            self.log_event(conn, f"checker_{'passed' if passed else 'rejected'}", "checker", "draft", draft_id, {"notes": notes})

    def approve_draft(self, draft_id: int, actor: str = "user") -> bool:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE drafts SET status = 'approved', updated_at = ? WHERE id = ? AND status = 'pending_approval'",
                (now, draft_id),
            )
            if cur.rowcount == 1:
                self.log_event(conn, "draft_approved", actor, "draft", draft_id)
                return True
            return False

    def reject_draft(self, draft_id: int, reason: str, edited_body: str = "", confirm_example: bool = False) -> bool:
        now = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute("SELECT body FROM drafts WHERE id = ?", (draft_id,)).fetchone()
            if not row:
                return False
            conn.execute(
                "UPDATE drafts SET status = 'rejected_by_user', user_feedback = ?, updated_at = ? WHERE id = ?",
                (reason, now, draft_id),
            )
            conn.execute(
                """
                INSERT INTO feedback_examples (draft_id, original_body, edited_body, reason, confirmed, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (draft_id, row["body"], edited_body, reason, int(confirm_example), now),
            )
            self.log_event(conn, "draft_rejected", "user", "draft", draft_id, {"reason": reason})
            return True

    def count_sends_today(self) -> int:
        today = utc_today_prefix()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM drafts
                WHERE channel = 'email'
                  AND (
                    (status = 'sent' AND sent_at LIKE ?)
                    OR (status = 'sending' AND sending_started_at LIKE ?)
                  )
                """,
                (f"{today}%", f"{today}%"),
            ).fetchone()
            return int(row["cnt"])

    def count_bounces_today(self) -> int:
        today = utc_today_prefix()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM events
                WHERE event_type IN ('contact_bounced', 'contact_blocked')
                  AND created_at LIKE ?
                """,
                (f"{today}%",),
            ).fetchone()
            return int(row["cnt"])

    def claim_draft_for_sending(self, draft_id: int, daily_cap: int = 15) -> bool:
        """Atomically transition approved -> sending if kill_switch is off and under daily_cap."""
        now = utc_now_iso()
        today = utc_today_prefix()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                ks = conn.execute("SELECT value FROM system_state WHERE key = 'kill_switch'").fetchone()
                if ks and ks["value"] == "1":
                    conn.execute("ROLLBACK")
                    return False

                cnt_row = conn.execute(
                    """
                    SELECT COUNT(*) AS cnt FROM drafts
                    WHERE channel = 'email'
                      AND (
                        (status = 'sent' AND sent_at LIKE ?)
                        OR (status = 'sending' AND sending_started_at LIKE ?)
                      )
                    """,
                    (f"{today}%", f"{today}%"),
                ).fetchone()
                if int(cnt_row["cnt"]) >= daily_cap:
                    conn.execute("ROLLBACK")
                    return False

                cur = conn.execute(
                    """
                    UPDATE drafts
                    SET status = 'sending', sending_started_at = ?, updated_at = ?
                    WHERE id = ? AND status = 'approved'
                    """,
                    (now, now, draft_id),
                )
                if cur.rowcount != 1:
                    conn.execute("ROLLBACK")
                    return False

                self.log_event(conn, "draft_claimed_sending", "orchestrator", "draft", draft_id)
                conn.execute("COMMIT")
                return True
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def mark_draft_sent(self, draft_id: int, gmail_message_id: str) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE drafts
                SET status = 'sent', gmail_message_id = ?, sent_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (gmail_message_id, now, now, draft_id),
            )
            self.log_event(conn, "draft_sent", "orchestrator", "draft", draft_id, {"gmail_message_id": gmail_message_id})

    def mark_draft_failed(self, draft_id: int, error: str) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                "UPDATE drafts SET status = 'failed', checker_notes = ?, updated_at = ? WHERE id = ?",
                (error, now, draft_id),
            )
            self.log_event(conn, "draft_failed", "orchestrator", "draft", draft_id, {"error": error})

    def recover_stuck_sending_drafts(
        self, check_sent_fn: Callable[[dict[str, Any]], str | None]
    ) -> dict[str, int]:
        """Reconcile drafts stuck in 'sending' after a crash against Gmail Sent mail."""
        recovered_sent = 0
        reset_approved = 0
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT d.*, c.email AS recipient_email
                FROM drafts d
                JOIN contacts c ON c.id = d.contact_id
                WHERE d.status = 'sending'
                """
            ).fetchall()

        for row in rows:
            draft = dict(row)
            msg_id = check_sent_fn(draft)
            if msg_id:
                self.mark_draft_sent(draft["id"], msg_id)
                recovered_sent += 1
            else:
                now = utc_now_iso()
                with self.connect() as conn:
                    conn.execute(
                        "UPDATE drafts SET status = 'approved', sending_started_at = '', updated_at = ? WHERE id = ? AND status = 'sending'",
                        (now, draft["id"]),
                    )
                    self.log_event(conn, "draft_reset_after_crash", "orchestrator", "draft", draft["id"])
                reset_approved += 1
        return {"recovered_sent": recovered_sent, "reset_approved": reset_approved}

    def list_drafts_by_status(self, status: str, limit: int = 50) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT d.*, c.name AS contact_name, c.email AS contact_email, c.company AS contact_company, c.contact_type
                FROM drafts d
                JOIN contacts c ON c.id = d.contact_id
                WHERE d.status = ?
                ORDER BY d.id ASC
                LIMIT ?
                """,
                (status, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_confirmed_feedback_examples(self, limit: int = 10) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM feedback_examples WHERE confirmed = 1 ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]
