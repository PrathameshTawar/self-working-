# CareerOS — Architecture v1.1

## Engineering Priority Order
1. Correctness
2. Data integrity
3. Security
4. Recoverability
5. Observability
6. Cost efficiency
7. Speed

**Core Principle:** No AI agent has unrestricted authority to execute an external action. AI agents propose structured decisions with evidence; deterministic services validate, authorize, execute, and independently verify them.

## System Layers
1. **CareerOS Dashboard (React + TypeScript)**: Monitoring, approvals, feedback, quality metrics, emergency stop.
2. **CareerOS Supervisor (Deterministic Python)**: Task planning, workflow state, and assignment.
3. **Intelligence Layer — 7 Functional Teams (LangGraph + Pydantic)**:
   - **Opportunity**: Job Research, Company Intelligence, Verification, Relocation Intelligence
   - **Career Profile**: Resume Matching, Profile Validation
   - **Outreach**: Email Research, Drafting, X Networking
   - **Applications**: Form Interpretation, Application Preparation
   - **Relationships**: Response Analysis, CRM updates, Follow-ups
   - **Interviews**: Company Research, Mock Interviews, Evaluation
   - **Governance**: Evidence Verification, Reporting, Failure Analysis
4. **Validation & Policy Layer**: Schema validation, evidence verification, permission checks, duplicate detection, human approval, risk assessment.
5. **Deterministic Execution Layer**: Gmail Connector, Job Application Executor (Playwright), X Connector, CRM Service, Scheduler (APScheduler), Notification Service (Telegram).
6. **Independent Verification Layer**: Provider receipts, delivery events, submission evidence, reconciliation.
7. **Authoritative Source of Truth**: PostgreSQL (SQLAlchemy + Alembic). Local Phase 1 prototype uses SQLite before migrating to PostgreSQL via Docker Compose.

## Location Policy & Job Ranking Algorithm
- **Pune, Maharashtra**: First preference (100/100) — onsite, hybrid, and remote.
- **Other Indian Cities**: Acceptable with relocation (85/100).
- **International Remote (from India)**: Included (90/100).
- **International Relocation-Required**: Separately evaluated (50/100 unless approved).

| Factor | Weight |
| --- | --- |
| Technical suitability | 30% |
| Compensation (target ₹60–70 LPA stretch) | 25% |
| Company and growth potential | 15% |
| Location preference | 15% |
| Role quality | 10% |
| Work arrangement | 5% |

**Relocation Intelligence Agent** evaluates: relocation required, relocation support, estimated cost of living, expected take-home compensation, office attendance, and India-remote eligibility.
