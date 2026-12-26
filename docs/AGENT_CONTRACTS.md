# CareerOS — Agent Contracts

Every AI agent must conform to a strict contract. No agent may call external execution tools directly.

## Mandatory Proposal Envelope
Every AI-generated decision affecting an external action must output:
- `decision`: Structured proposal payload (Pydantic schema)
- `evidence`: Source URLs, quotes, or verified `profile.yaml` / DB record IDs
- `confidence`: Float `[0.0, 1.0]` (never treated as proof of correctness)
- `missing_information`: Explicit list of gaps
- `model_version` & `prompt_version`
- `validation_result`: Populated by the deterministic Validation & Policy Layer

## Team Contracts Summary

| Team / Agent | Permitted Tools | Prohibited Actions | Timeout / Retry |
| --- | --- | --- | --- |
| **Opportunity** (Job Research, Relocation Intelligence) | Read-only web/API fetchers, DB read | Submitting applications, sending emails | 30s / 2 retries on network |
| **Career Profile** (Resume Matching, Profile Validation) | Read `profile.yaml`, read job records | Inventing skills, companies, degrees, or years | 20s / 1 retry |
| **Outreach** (Email Research, Drafting, X Networking) | Read contact & profile records, read confirmed feedback | Calling Gmail send or X API directly | 20s / 1 retry |
| **Applications** (Form Interpretation, Preparation) | Read job & profile records, read form schema | Clicking submit without approval & verification | 30s / 1 retry |
| **Relationships** (Response Analysis) | Read inbox messages as **untrusted data** | Calling any send/write-external tool | 15s / 1 retry |
| **Interviews** (Company Research, Mock Interview) | Read job/company records, web search | Modifying CRM or sending external messages | 30s / 1 retry |
| **Governance** (Evidence Verifier, Failure Analysis) | Read audit events, receipts, DB state | Mutating past audit logs | 20s / 1 retry |
