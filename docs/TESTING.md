# CareerOS — Testing Strategy & Release Criteria

## Testing Layers
1. **Unit testing**: Business logic, ranking weights, fact-checker rules, state transitions.
2. **Integration testing**: DB transactions, Alembic migrations, API endpoints, OAuth mocks.
3. **Contract testing**: Pydantic validation of all agent proposal envelopes.
4. **End-to-end testing**: Discovery → Ranking → Preparation → Approval → Execution (mocked) → Reconciliation.
5. **Regression testing**: Re-run all previously fixed bugs (e.g., trap drafts, bounce thresholds).
6. **Security testing**: Prompt injection in emails/job descriptions, unauthorized Telegram chat IDs.
7. **Failure injection**: Mid-send crashes, 401/403 auth expiry, network timeouts.
8. **Recovery testing**: Stuck `SENDING` / `SUBMITTING` reconciliation on restart.
9. **Load / concurrency testing**: Atomic daily-cap enforcement under concurrent claims.
10. **Human acceptance testing**: 5-day dry run, 7/10 top job relevance, 0 missed interview invites.

## Synthetic Test Datasets
Maintain offline datasets (no real emails or submissions during automated tests):
- 100 sample recruiter contacts & invalid/bounced/blocklisted addresses
- 100 sample job postings (Pune, India-wide, international remote, duplicates, conflicting salaries)
- Malicious prompt-injection job descriptions and emails
- Simulated provider errors (401, 429, 500, timeout)

## CareerOS System Health Metrics (Displayed Separately)
- Approval enforcement rate in tests (target: 100%)
- Duplicate actions in tests (target: 0)
- External action audit coverage (target: 100%)
- Unresolved critical test failures (target: 0)
