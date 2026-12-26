# CareerOS — Failure Recovery & Reliability

## Three-Category Retry Rule
Retries must NEVER blindly loop over external mutations:
1. **Definitely not executed** (e.g., validation error, pre-request timeout): Safe to retry with backoff.
2. **Definitely executed** (provider receipt received): Reconcile DB state; do not retry.
3. **Outcome unknown** (network drop or crash mid-send/mid-submit): **Must reconcile** against provider state (e.g. Gmail `Sent` folder or application confirmation) before any retry.

## Explicit State Machines
- **Email states:** `DRAFT -> APPROVED -> QUEUED -> SENDING -> ACCEPTED -> DELIVERED | BOUNCED | UNKNOWN`
- **Application states:** `DISCOVERED -> VERIFIED -> RANKED -> PREPARED -> APPROVED -> SUBMITTING -> SUBMITTED | FAILED | UNKNOWN`
Transitions are enforced in database transactions; illegal jumps (e.g. `DISCOVERED -> SUBMITTED`) are rejected.

## Core Safeguards
- **Idempotency Manager:** Unique keys on `(contact_id, campaign_step, channel)` and `(job_id, candidate_id)`.
- **Circuit Breaker:** Automatically trips `kill_switch` if daily bounces > 2, spam blocks >= 1, or auth expires (`401`/`403`/revoked token).
- **Emergency Stop:** Global `kill_switch` checked inside atomic `BEGIN IMMEDIATE` DB claims before every external send/submit.
- **Persistent Checkpoints:** LangGraph and workflow state stored in DB; chat history is never authoritative.
