# CareerOS Testing and Acceptance Specification

**Version:** 1.0  
**Status:** Design specification — targets are proposed acceptance criteria, not measured results.

## 1. Testing principles

- Test deterministic business rules independently from LLM behavior.
- Use synthetic data and mocked providers by default.
- Never send real email, X messages, or job applications from automated tests.
- Test negative paths and recovery, not only happy paths.
- A passing test suite does not prove provider delivery or real-world hiring success.
- Keep test results, denominators, and known gaps visible.

## 2. Test layers

| Layer | Purpose | Examples |
|---|---|---|
| Unit | Isolated logic | Email normalization, scoring, state transitions |
| API | HTTP behavior and authorization | Contact CRUD, approval endpoints |
| Integration | Components with test database/provider mocks | Repository transactions, Gmail adapter mock |
| Contract | External adapter schemas and agent schemas | Provider response parsing |
| End-to-end | Full local workflows | Import contacts → draft → approval queue |
| Security | Access and trust boundaries | Auth, secret redaction, prompt injection |
| Failure injection | Fault behavior | Timeout, 429, 5xx, database disconnect |
| Recovery | Restart and reconciliation | Resume pending workflow without duplicate send |
| Load | Capacity and latency | Import volume, concurrent read workflows |
| Human acceptance | User task completion | Review contact import and approve a draft |

## 3. Synthetic test dataset

Create generated fixtures only:
- 100 synthetic contacts with varied names, roles, and domains.
- Duplicate contacts with case/whitespace variations in email.
- Invalid and missing email addresses.
- 100 synthetic job listings.
- Duplicate jobs from multiple sources.
- Stale and closed jobs.
- Conflicting salary and location details.
- Missing company identity and ambiguous domains.
- Malicious job descriptions and prompt-injection content.
- Mock application forms with unexpected questions.
- Mock email provider responses: accepted, rejected, deferred, bounce, timeout.
- Mock X responses: permission denied, rate limited, unavailable.

Do not use real personal contact lists in CI.

## 4. Critical invariants

These invariants must be tested across relevant layers:

1. Contact import never sends an email.
2. Re-importing the same file does not create duplicate contacts.
3. Duplicate external action keys cannot be executed twice.
4. No external action occurs without valid approval.
5. Kill switch blocks all external write operations.
6. An unknown send/submit outcome is never reported as success.
7. Unknown external outcomes are reconciled before retry.
8. Hard-bounced and complained-about addresses are suppressed.
9. A reply pauses automated follow-up.
10. No unsupported profile facts are added to resumes or application answers.
11. External content cannot change agent permissions or system policy.
12. All external actions have audit records.
13. Workflow state survives application restart.
14. Failed and blocked tasks remain visible.
15. Secrets are absent from logs, prompts, and API responses.

## 5. Contact import test cases

- Valid CSV and XLSX import.
- Missing required column.
- Extra unknown columns.
- Empty file and malformed file.
- Invalid email.
- Email normalization (`Name@Example.com` and whitespace).
- Duplicate rows within one file.
- Duplicate against existing database.
- Re-upload identical file.
- Partial row failure.
- Large file limit.
- Preview then cancel.
- Preview then confirm.
- Database failure during commit (transaction rollback).
- Import summary reports inserted, updated, skipped, and invalid rows accurately.

Acceptance: no duplicate contacts; no unintended overwrite; no external communication; failures are visible.

## 6. Approval and authorization tests

Test:
- No approval.
- Expired approval.
- Approval for a different recipient/action.
- Approval revoked before execution.
- User lacks permission.
- Kill switch active.
- Integration disabled.
- Rate/budget limit exceeded.
- Two workers racing for one approved action.
- Approval replay attempt.

Acceptance: only the exact approved action can execute, once, under valid policy.

## 7. Email tests

Use a fake provider adapter. Cover:
- Provider accepts request.
- Provider rejects invalid recipient.
- Rate limit with `Retry-After`.
- Transient server error.
- Authentication revoked.
- Timeout before dispatch.
- Timeout after possible dispatch.
- Duplicate queue delivery.
- Hard bounce.
- Soft bounce/deferred.
- Complaint.
- Reply received before scheduled follow-up.
- Missing delivery event.

Acceptance: statuses reflect provider evidence; no inbox-placement claim; no blind retry after ambiguous outcome; suppression and reply-pause rules work.

## 8. Job discovery and application tests

Discovery:
- Duplicate listing across sources.
- Closed/stale listing.
- Location mismatch.
- Remote role not eligible from India.
- Salary missing or contradictory.
- Fake or ambiguous company identity.
- Source URL unavailable.

Preparation/submission:
- All required questions answerable from profile.
- Unknown question requiring user input.
- Unsupported qualification request.
- Resume upload failure.
- CAPTCHA encountered.
- Timeout after submit.
- Confirmation evidence available.
- Adapter page structure changed.
- Duplicate application attempt.

Acceptance: uncertain or incomplete data is labelled; no fabricated answer; no blind repeat submission; submission success requires evidence.

## 9. Agent evaluation

For each agent, measure separately:
- Schema-valid output rate.
- Evidence coverage for factual claims.
- Unsupported-claim rate.
- Correct handling of missing/conflicting information.
- Prompt-injection resistance.
- Task completion rate.
- Human correction rate.
- Cost and latency.

Maintain a versioned evaluation set and regression tests. Do not use a single aggregate score that hides critical failures.

## 10. Failure-injection and recovery tests

Simulate:
- Process crash before provider call.
- Process crash after provider call but before database update.
- Database unavailable.
- Provider timeout.
- Provider sends duplicate webhook.
- Webhook arrives out of order.
- Worker lease expires while worker is active.
- Two workers claim same task.
- Integration credentials revoked.
- Kill switch activated while work is queued.
- Backup restore.

Acceptance: recovery produces no duplicate external action, no false success, and no silent task loss.

## 11. Security tests

- Unauthenticated API access.
- Cross-user/object authorization checks where applicable.
- SQL injection and unsafe query handling.
- XSS in imported contact/job fields.
- CSV formula injection in exports.
- Secret leakage in logs.
- OAuth token access restrictions.
- Prompt injection in job description/email/post.
- Malicious file type and oversized upload.
- Rate limiting and abuse controls.
- Dependency and container vulnerability checks.

## 12. Proposed release gates

These are targets to validate, not current performance claims.

| Metric | Initial release gate |
|---|---:|
| Duplicate contacts from repeated import | 0 |
| Duplicate external actions in tested retry/race cases | 0 |
| Unauthorized external actions in policy tests | 0 |
| False success reports in tested ambiguous cases | 0 |
| Critical data loss in recovery tests | 0 |
| External actions with audit record | 100% |
| Tested approval enforcement cases passed | 100% |
| Failed/unknown tasks visible in dashboard | 100% |
| Persisted committed data survives restart tests | 100% |
| Known critical security findings | 0 unresolved |

Report every metric with numerator, denominator, test date, and test suite version. Do not label the product “production ready” until the release gates and operational recovery checks pass.

## 13. Manual acceptance checklist

Before enabling a feature:
- [ ] User can understand its current state.
- [ ] User can inspect the evidence behind important claims.
- [ ] User can cancel or pause safe pending work.
- [ ] User can see why an action was blocked.
- [ ] User can recover from a failed integration.
- [ ] User can export their records.
- [ ] Documentation matches the implemented behavior.
- [ ] Automated tests pass.
- [ ] No live external action was triggered by tests.

## 14. Test execution policy

- Run fast unit tests on every change.
- Run API/integration tests before merging.
- Run E2E and security regression tests before releases.
- Keep provider contract tests isolated from real credentials.
- Use a separate test database.
- Never point automated tests at production.
- Record test command, environment, result, and commit hash.
