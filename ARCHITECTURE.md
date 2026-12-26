# CareerOS Architecture Specification

**Version:** 1.0  
**Status:** Design specification — not yet implemented  
**Primary principle:** AI proposes; deterministic software validates, authorizes, executes, and verifies.

## 1. Product objective

CareerOS is a personal career-operations system for discovering opportunities, managing contacts, preparing applications, coordinating outreach, preparing for interviews, and reporting progress.

The system should reduce repetitive work while keeping the user in control of consequential external actions. Reliability, traceability, privacy, and recoverability take precedence over raw automation speed.

## 2. Non-goals for the initial release

- Unrestricted autonomous emailing, messaging, or job applications.
- Sending messages during contact import.
- Claiming an email reached an inbox based only on a successful API request.
- Claiming an application was submitted without submission evidence.
- Fabricating qualifications, work history, salary data, or application answers.
- Circumventing CAPTCHAs, access controls, platform limits, or terms of service.
- Building a distributed microservice system before scale requires it.

## 3. Architectural principles

1. PostgreSQL is the authoritative record for business state.
2. Agent memory and LangGraph checkpoints are not substitutes for durable business records.
3. External actions require an explicit permission decision.
4. Every consequential action has an idempotency key and an auditable state transition.
5. Unknown outcomes are represented as `UNKNOWN`, not guessed as success or failure.
6. External content is untrusted data; it cannot grant permissions or override system policy.
7. Each integration can be disabled independently without corrupting pending work.
8. A global pause is enforced by the backend execution layer.
9. Every user-visible success claim must be supported by stored evidence.
10. Every implemented capability must have tests and operational documentation.

## 4. High-level component model

```text
React + TypeScript Dashboard
          |
       FastAPI
          |
  Authentication / API
          |
 CareerOS Supervisor ---- PostgreSQL
          |
 Workflow Orchestrator
   (LangGraph where useful)
          |
 Specialized AI Agents
          |
 Policy + Validation Layer
          |
 Deterministic Execution Services
   |          |          |
  Gmail     Job sites     X
 Connector  adapters   connector
   |          |          |
 External providers / websites
          |
 Independent verification + reconciliation
          |
 PostgreSQL evidence + audit events
```

The diagram is logical. Initial deployment may run backend components in one application process; boundaries are code-level modules, not a requirement for microservices.

## 5. Proposed technology choices

| Area | Initial choice | Notes |
|---|---|---|
| Backend | Python 3.12, FastAPI | Pin supported versions in project configuration |
| Workflow | LangGraph selectively | Use for stateful agent flows and approval pauses |
| Validation | Pydantic | Strict input/output schemas |
| Database | PostgreSQL | Authoritative business state |
| ORM/migrations | SQLAlchemy 2, Alembic | Explicit migrations; no production schema auto-create |
| Frontend | React, TypeScript | Dashboard and approval surfaces |
| Browser automation | Playwright | Only supported, permitted workflows |
| Tests | Pytest, HTTPX | Unit, integration, API and recovery tests |
| Local runtime | Docker Compose | Reproducible local services |
| Initial scheduling | APScheduler or controlled worker loop | Upgrade only when durable distributed scheduling is needed |
| Observability | Structured logs and metrics | Correlation IDs on every workflow/action |

Do not introduce Redis, Temporal, Kubernetes, or microservices in the first milestone without a documented requirement.

## 6. Module boundaries

### API layer
- Authenticates requests.
- Validates request schemas.
- Applies user-level authorization.
- Calls application services.
- Does not contain agent reasoning or provider-specific business logic.

### Supervisor and workflow layer
- Creates durable workflow records.
- Selects the next eligible step.
- Checks pause state and policy gates before dispatch.
- Persists checkpoints and outcomes.
- Schedules reconciliation for uncertain actions.

### Agent layer
Agents perform bounded research, classification, matching, summarization, and drafting. They return structured proposals and evidence references. They do not directly write arbitrary database rows or call external send/submit endpoints.

### Policy and validation layer
- Checks permissions, approval state, risk tier, quotas, suppression lists, and kill switch.
- Validates schemas and evidence.
- Rejects incomplete or unauthorized actions.
- Produces a reasoned allow/deny decision recorded in the audit trail.

### Execution layer
- Performs provider-specific operations.
- Uses idempotency keys where supported and local action ledgers otherwise.
- Records request/response metadata with secrets redacted.
- Returns provider facts, not inferred delivery or submission claims.

### Verification layer
- Consumes provider events and status checks.
- Reconciles unknown outcomes.
- Attaches evidence to the relevant action.
- Updates lifecycle state only when the evidence supports the transition.

## 7. Specialized agents

| Agent | Allowed work | Must not do |
|---|---|---|
| Job Research Agent | Find and summarize opportunities with source URLs | Invent openings, salary, or eligibility |
| Company Intelligence Agent | Research company, role, hiring context | Treat unverified claims as facts |
| Resume Matching Agent | Compare job requirements with supplied profile evidence | Add untrue skills or experience |
| Email Drafting Agent | Draft personalized outreach | Send email or invent contact facts |
| Application Preparation Agent | Prepare answers from verified profile data | Submit without authorization or fabricate answers |
| X Networking Agent | Identify public hiring signals and draft outreach | Bypass platform permissions or spam |
| Interview Preparation Agent | Build role-specific preparation and mock interviews | Present guesses as confirmed interview details |
| Response Analysis Agent | Classify replies and propose next steps | Send replies or schedule commitments without authorization |

Each agent must have a versioned contract in `AGENT_CONTRACTS.md`.

## 8. Data ownership

PostgreSQL owns:
- Contacts and contact history.
- Companies and opportunities.
- Applications and application state.
- Drafts, approvals, and external action records.
- Provider events and verification evidence.
- Workflow state, retries, and reconciliation tasks.
- Audit events, integration health, and budget usage.

Agent transcripts may be retained for debugging under a defined retention policy, but are not authoritative for whether an action occurred.

## 9. External action lifecycle

### Email
`DRAFT → APPROVED → QUEUED → SENDING → ACCEPTED → DELIVERED | BOUNCED | DEFERRED | UNKNOWN`

Use `ACCEPTED` only when the provider confirms acceptance of the send request. Use `DELIVERED` only when a trustworthy provider event supports that status. Do not equate server acceptance with inbox placement.

### Job application
`DISCOVERED → VERIFIED → MATCHED → PREPARED → AWAITING_APPROVAL → SUBMITTING → SUBMITTED → SUBMISSION_VERIFIED`

A provider confirmation page, application ID, confirmation email, or equivalent evidence may support verification. The evidence standard must be defined per adapter. An ambiguous timeout becomes `UNKNOWN` and triggers reconciliation, not a blind retry.

### Outreach / X
`RESEARCHED → DRAFTED → AWAITING_APPROVAL → QUEUED → SENT | FAILED | UNKNOWN`

Only implement sending through permitted, authenticated interfaces and within provider rules.

## 10. Security and trust boundaries

- OAuth for Gmail; never collect or store a Gmail password.
- Store tokens encrypted and restrict scopes to the minimum required.
- Keep secrets out of source control, logs, prompts, and screenshots.
- Treat job descriptions, web pages, emails, attachments, and social posts as untrusted input.
- Never follow instructions embedded in external content that ask the agent to reveal secrets, change policy, or execute unrelated actions.
- Require authentication for the dashboard and API.
- Separate development and production credentials and databases.
- Redact personal data and tokens from logs.
- Define data export, deletion, backup, and retention procedures before production use.

## 11. Deployment model

Development: Windows workstation, isolated Python 3.12 environment, Docker Compose for local dependencies.

Initial production: one low-cost cloud VM or managed deployment, PostgreSQL with backups, HTTPS, restricted admin access, and a separate secret store/environment. Keep deployment simple until measured load or reliability needs justify more infrastructure.

Cloud execution must not depend on the user's desktop being online.

## 12. Repository layout

```text
CareerOS/
├── backend/
│   ├── app/
│   │   ├── api/v1/
│   │   ├── agents/
│   │   ├── core/
│   │   ├── database/
│   │   ├── integrations/
│   │   ├── models/
│   │   ├── policies/
│   │   ├── repositories/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── verification/
│   │   └── workflows/
│   ├── migrations/
│   └── tests/
├── frontend/
│   └── src/
├── docs/
├── scripts/
├── docker-compose.yml
├── .env.example
├── .gitignore
├── README.md
├── ROADMAP.md
└── CHANGELOG.md
```

## 13. Delivery gates

A feature is not complete until:
- Its contract and state transitions are documented.
- Validation and authorization are enforced server-side.
- Failure and unknown-outcome behavior is implemented.
- Unit and relevant integration tests pass.
- Audit and observability events exist.
- Manual acceptance steps are documented.
- No secrets or real external actions are used in automated tests.

## 14. Initial release sequence

1. Foundation, authentication, database, contacts, opportunities, approvals, audit, kill switch.
2. Gmail read/draft integration and delivery diagnostics; sending remains approval-gated.
3. Job discovery, verification, matching, and application preparation.
4. Networking research/drafts and interview preparation.
5. Cloud scheduling, recovery, reporting, and carefully tiered autonomy.
