# Career OS — Job Hunt Agent System

A deterministic-orchestrator job hunt system built in Python. Workers never message each other freely; they read and write SQLite rows under strict state-machine guards, a deterministic Fact-Checker, and human-in-the-loop approval.

## Architecture (Phase 0 + Phase 1)

- **Orchestrator (`src/career_os/orchestrator.py`)**: Plain Python code (not an LLM) enforcing daily caps (max 15/day), `STOP` kill switch, bounce circuit breaker (>2 bounces pauses sending), and crash recovery.
- **Database (`src/career_os/db.py`)**: SQLite with `UNIQUE(contact_id, campaign_step, channel)` and atomic `approved -> sending -> sent` transitions.
- **Email Verification (`src/career_os/verify_email.py`)**: Syntax check, permanent `data/do_not_send.txt` blocklist (seeded with your Dec 21–26 bounces), and DNS MX record lookup.
- **Fact-Checker (`src/career_os/checker.py`)**: Blocks any draft with unverified skills, companies, degrees, years of experience, placeholders, unknown URLs, or missing opt-out line against `data/profile.yaml`.
- **Drafter (`src/career_os/drafter.py`) & X Helper (`src/career_os/x_outreach.py`)**: Drafts cold emails (and manual-send X DMs/replies).
- **Triage (`src/career_os/triage.py`)**: Classifies incoming mail as untrusted data with **no send tool**.
- **Telegram Bot (`src/career_os/telegram_bot.py`)**: Approve/reject drafts and `/stop`, `/resume`, `/status` restricted to `TELEGRAM_ALLOWED_CHAT_ID`.

## Quickstart

1. Install dependencies with `uv`:
   ```powershell
   uv sync --extra dev
   ```
2. Copy `.env.example` to `.env` and fill in your API keys / paths.
3. Update `data/profile.yaml` with your full verified resume facts.
4. Run the reliability & failure test suite (all 7 guards must pass before live use):
   ```powershell
   uv run pytest -v
   ```
5. Try a safe dry-run with the sample CSV:
   ```powershell
   uv run career-os import-contacts data/contacts.sample.csv
   uv run career-os prepare-drafts
   uv run career-os list-pending
   uv run career-os approve 1
   uv run career-os send-approved
   ```
