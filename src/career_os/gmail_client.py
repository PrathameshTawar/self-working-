"""Gmail API transport with dry-run mode, sent-mail reconciliation, and auth error handling."""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Protocol


class AuthExpiredError(RuntimeError):
    """Raised when Gmail OAuth token is expired or revoked."""


@dataclass(frozen=True)
class IncomingMessage:
    message_id: str
    sender: str
    subject: str
    body: str


class EmailTransport(Protocol):
    def send_email(self, to_email: str, subject: str, body: str) -> str:
        """Send an email and return the provider message ID."""
        ...

    def find_sent_message(self, to_email: str, subject: str) -> str | None:
        """Check Sent mail for an already-sent message (used for crash recovery)."""
        ...

    def fetch_recent_inbox(self, max_results: int = 25) -> list[IncomingMessage]:
        """Fetch recent inbox messages for bounce/reply triage."""
        ...


class DryRunTransport:
    """In-memory / no-op transport for safe dry runs and testing."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, str]] = []
        self.inbox_messages: list[IncomingMessage] = []
        self._counter = 0

    def send_email(self, to_email: str, subject: str, body: str) -> str:
        self._counter += 1
        msg_id = f"dryrun-{self._counter}"
        self.sent_messages.append(
            {"id": msg_id, "to": to_email.lower(), "subject": subject, "body": body}
        )
        return msg_id

    def find_sent_message(self, to_email: str, subject: str) -> str | None:
        target = to_email.lower()
        for msg in self.sent_messages:
            if msg["to"] == target and msg["subject"] == subject:
                return msg["id"]
        return None

    def fetch_recent_inbox(self, max_results: int = 25) -> list[IncomingMessage]:
        return self.inbox_messages[:max_results]


class GmailAPITransport:
    """Real Gmail API transport using OAuth2 desktop credentials."""

    SCOPES = [
        "https://www.googleapis.com/auth/gmail.send",
        "https://www.googleapis.com/auth/gmail.readonly",
    ]

    def __init__(self, credentials_path: Path, token_path: Path, sender_email: str = "") -> None:
        self.credentials_path = Path(credentials_path)
        self.token_path = Path(token_path)
        self.sender_email = sender_email
        self._service = None

    def _get_service(self):
        if self._service is not None:
            return self._service

        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        creds = None
        if self.token_path.exists():
            creds = Credentials.from_authorized_user_file(str(self.token_path), self.SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except RefreshError as exc:
                    raise AuthExpiredError(f"Gmail OAuth refresh failed: {exc}") from exc
            else:
                if not self.credentials_path.exists():
                    raise AuthExpiredError(
                        f"Missing Gmail credentials file at {self.credentials_path}"
                    )
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self.credentials_path), self.SCOPES
                )
                creds = flow.run_local_server(port=0)
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            self.token_path.write_text(creds.to_json(), encoding="utf-8")

        self._service = build("gmail", "v1", credentials=creds)
        return self._service

    def send_email(self, to_email: str, subject: str, body: str) -> str:
        from googleapiclient.errors import HttpError

        msg = EmailMessage()
        msg["To"] = to_email
        if self.sender_email:
            msg["From"] = self.sender_email
        msg["Subject"] = subject
        msg.set_content(body)
        encoded = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

        last_err: Exception | None = None
        for attempt in range(3):
            try:
                service = self._get_service()
                res = (
                    service.users()
                    .messages()
                    .send(userId="me", body={"raw": encoded})
                    .execute()
                )
                return str(res["id"])
            except HttpError as exc:
                status = getattr(exc.resp, "status", None)
                if status in (401, 403):
                    raise AuthExpiredError(f"Gmail auth error ({status}): {exc}") from exc
                last_err = exc
                time.sleep(2**attempt)
        raise RuntimeError(f"Gmail send failed after retries: {last_err}")

    def find_sent_message(self, to_email: str, subject: str) -> str | None:
        service = self._get_service()
        safe_subj = subject.replace('"', "")
        query = f'in:sent to:{to_email} subject:"{safe_subj}"'
        res = service.users().messages().list(userId="me", q=query, maxResults=1).execute()
        msgs = res.get("messages", [])
        return str(msgs[0]["id"]) if msgs else None

    def fetch_recent_inbox(self, max_results: int = 25) -> list[IncomingMessage]:
        service = self._get_service()
        res = service.users().messages().list(userId="me", q="in:inbox", maxResults=max_results).execute()
        items: list[IncomingMessage] = []
        for m in res.get("messages", []):
            detail = service.users().messages().get(userId="me", id=m["id"], format="metadata").execute()
            headers = {h["name"].lower(): h["value"] for h in detail.get("payload", {}).get("headers", [])}
            items.append(
                IncomingMessage(
                    message_id=str(m["id"]),
                    sender=headers.get("from", ""),
                    subject=headers.get("subject", ""),
                    body=detail.get("snippet", ""),
                )
            )
        return items
