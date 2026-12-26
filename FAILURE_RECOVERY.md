# CareerOS Failure and Recovery Specification

**Version:** 1.0  
**Status:** Design specification — implementation required before external actions are enabled.

## 1. Recovery objective

CareerOS must never silently convert uncertainty into success. It must preserve enough state and evidence to determine what happened, resume safe work, and prevent duplicate external actions.

## 2. Universal action record

Every external action must have a durable record containing:
- `action_id` and idempotency key.
- Workflow and task IDs.
- Action type and target identity.
- Approval ID and approval timestamp.
- Integration/provider and adapter version.
- Current state and state history.
- Attempt count and timestamps.
- Redacted request metadata.
- Provider response/reference ID where available.
- Verification evidence and evidence timestamp.
- Last error code/category and safe diagnostic message.
- Next retry or reconciliation time.

Never store access tokens, passwords, or unnecessary message contents in ordinary logs.

## 3. Outcome classification

Every external write operation must resolve to one of three execution outcomes:

| Outcome | Meaning | Permitted next step |
|---|---|---|
| `NOT_EXECUTED` | Reliable evidence shows provider action did not occur | Retry if policy and retry budget permit |
| `EXECUTED` | Provider confirms action occurred | Verify/track result; do not repeat |
| `UNKNOWN` | Timeout, connection loss, or ambiguous response | Reconcile before any retry |

A network timeout does not prove the provider did nothing.

## 4. Idempotency and duplicate prevention

1. Generate a stable idempotency key before dispatch.
2. Enforce a unique database constraint for the action key.
3. Persist the action record before calling the provider.
4. Pass the key to the provider if supported.
5. If unsupported, use a local action ledger and provider-side lookup where possible.
6. After an ambiguous response, query provider state or wait for provider events.
7. Never issue a fresh key merely to force a retry of an uncertain action.
8. If the outcome cannot be reconciled, keep it `UNKNOWN` and request human review.

## 5. Email failure handling

### Send flow
`DRAFT → APPROVED → QUEUED → SENDING → ACCEPTED | FAILED | UNKNOWN`

After acceptance, delivery tracking may transition to `DELIVERED`, `DEFERRED`, `BOUNCED`, or remain `UNKNOWN`, depending on provider evidence.

### Cases
- Invalid recipient detected before send: reject draft/send request and mark address invalid only when evidence supports it.
- Provider rejects request: record provider error; retry only if classified transient and safe.
- Timeout after request: mark `UNKNOWN`; reconcile by provider message ID, sent folder/thread, or provider event before retry.
- Hard bounce: suppress future sends to that address pending explicit correction.
- Spam complaint: immediately suppress future sends to that recipient.
- Reply detected: pause automated follow-up and flag for review.
- Delivery event absent: show `UNKNOWN`, not `DELIVERED`.
- Deferred event: retain deferred state and follow provider-specific retry policy.

Do not claim inbox placement based on a delivery event; the event generally supports receiving-server acceptance, not inbox placement.

## 6. Job application failure handling

### Submission flow
`PREPARED → AWAITING_APPROVAL → SUBMITTING → SUBMITTED | FAILED | UNKNOWN → SUBMISSION_VERIFIED`

Cases:
- Validation error before submission: return to preparation with exact missing fields.
- CAPTCHA or unexpected question: pause for the user; do not bypass.
- Upload failure: verify whether any submission occurred before restarting.
- Timeout after clicking submit: mark `UNKNOWN`; inspect confirmation state or application history.
- Confirmation page/application ID found: attach evidence and mark submitted/verified according to adapter criteria.
- No confirmation evidence: do not report success.
- Site layout/API change: disable affected adapter, preserve task and screenshots/diagnostics where lawful, notify user.
- Duplicate opportunity: link to canonical opportunity; do not submit twice without explicit user direction.

## 7. Workflow recovery

On service restart:
1. Load non-terminal workflows from PostgreSQL.
2. Identify tasks left in `RUNNING` or `SENDING` beyond their lease/deadline.
3. Reconcile any external action that may have been dispatched.
4. Resume only tasks whose previous step is known to be complete or safely not executed.
5. Move ambiguous tasks to `NEEDS_REVIEW`.
6. Record recovery decisions and timestamps.

Use leases or row-level locking to prevent two workers from executing the same task concurrently. Use transactions for state changes and outbox-style dispatch where appropriate.

## 8. Retry policy

Retries must be:
- Bounded.
- Classified by error type.
- Delayed with backoff and jitter for transient failures.
- Recorded in the audit trail.
- Disabled for policy/security failures.
- Disabled for external actions with unresolved `UNKNOWN` outcomes.

Example initial defaults (tune with provider documentation and tests):
- Connection setup failure before request dispatch: up to 3 retries.
- Provider rate limit: honor `Retry-After`; do not exceed workflow deadline.
- Provider 5xx: bounded retry only if action is known not to have executed or provider idempotency makes retry safe.
- Authentication failure: stop and request reconnection.
- Validation/permission failure: no automatic retry.
- Unknown send/submit outcome: reconcile, never blind retry.

These are starting policy values, not a claim about every provider's behavior.

## 9. Global kill switch

The kill switch must be checked:
- Before workflow dispatch.
- Before agent tool access.
- Immediately before every external write operation.
- Before scheduling retries.

When enabled:
- Block new external sends/submissions/messages.
- Cancel queued actions where safe.
- Do not erase drafts or evidence.
- Continue read-only reconciliation and health checks if safe.
- Show the reason, actor, timestamp, and current state.
- Require an authorized user action to resume.

The backend enforces the switch; hiding a dashboard button is not sufficient.

## 10. Integration circuit breaker

Track consecutive failures and integration health. When a provider is unhealthy:
- Stop new writes to that integration.
- Preserve queued tasks.
- Allow safe read-only diagnostics if available.
- Notify the user.
- Require health checks or an explicit recovery policy before reopening.

Do not let one failing integration block unrelated workflows.

## 11. Database and backup recovery

- Use Alembic migrations with reviewed upgrade scripts.
- Back up PostgreSQL on a defined schedule.
- Encrypt backups and restrict access.
- Test restoration into an isolated environment.
- Record backup completion and restore-test date.
- Never treat a successful backup command as proof of recoverability without restore testing.
- Keep audit history append-only at the application layer.
- Use transactions and constraints to protect invariants.

## 12. Failure visibility

Every failed, blocked, deferred, or unknown task must appear in the dashboard with:
- Human-readable status.
- What was attempted.
- What is known and unknown.
- Evidence available.
- Whether external action may have occurred.
- Safe next action.
- Whether user input is required.

No silent failures and no green success indicators for unknown outcomes.
