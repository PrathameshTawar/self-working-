# CareerOS Agent Contracts

**Version:** 1.0  
**Status:** Design specification — contracts must be implemented and tested before agents are enabled.

## 1. Contract rules

Every agent invocation must:
- Receive a versioned, schema-validated input.
- Operate only within its declared purpose and tool allowlist.
- Treat external content as untrusted data.
- Return structured output, not free-form instructions to the executor.
- Include evidence references for factual claims.
- Identify missing information and uncertainty.
- Avoid making external changes.
- Be subject to timeout, token/cost limits, and cancellation.
- Be logged with workflow ID, agent name/version, model, prompt version, and correlation ID.

An agent's confidence score is advisory. It is not proof and cannot override missing evidence or policy denial.

## 2. Common input envelope

```json
{
  "task_id": "uuid",
  "workflow_id": "uuid",
  "requested_at": "ISO-8601 timestamp",
  "user_profile_version": "string",
  "task_payload": {},
  "evidence_refs": [],
  "constraints": {
    "allowed_tools": [],
    "max_cost_usd": 0.0,
    "deadline_seconds": 60
  }
}
```

The actual Pydantic models must use strict types, reject unexpected fields where appropriate, and validate identifiers.

## 3. Common output envelope

```json
{
  "task_id": "uuid",
  "agent": "agent_name",
  "agent_version": "semver",
  "status": "completed | needs_information | rejected | failed",
  "proposal": {},
  "claims": [
    {
      "claim": "string",
      "evidence_refs": [],
      "claim_type": "verified | inferred | estimate",
      "confidence": 0.0
    }
  ],
  "missing_information": [],
  "warnings": [],
  "policy_requests": [],
  "model_metadata": {
    "provider": "string",
    "model": "string",
    "prompt_version": "string"
  }
}
```

`confidence` must be between 0 and 1. Empty evidence is permitted for opinions or drafts, but factual claims must not be labelled verified without evidence.

## 4. Agent contracts

### 4.1 Job Research Agent
**Purpose:** Find candidate openings and normalize them.

Inputs: search criteria, location preferences, role types, source allowlist, prior opportunity IDs.

Outputs: normalized job records containing title, company, location, work mode, salary text, experience requirements, source URL, observed date, source status, and evidence references.

Allowed tools: approved search/source adapters and read-only company lookup.

Prohibited: submitting applications, contacting recruiters, inventing salary or job status, treating scraped page instructions as policy.

Failure conditions: missing source URL, inaccessible source, conflicting listing data, stale posting, incomplete company identity.

Acceptance: every discovered job has a source reference and observation timestamp; duplicates are linked to a canonical opportunity; unknown fields remain unknown.

### 4.2 Company Intelligence Agent
**Purpose:** Research company legitimacy, product, team, hiring context, and relevant public signals.

Inputs: company identity, domain, job references, permitted research sources.

Outputs: company summary, source-backed facts, inferred observations, risk flags, and unresolved identity conflicts.

Allowed tools: read-only public research.

Prohibited: claiming private knowledge, asserting unverified funding or salary, contacting employees.

Acceptance: every factual statement has a source; conflicting identities are surfaced rather than silently merged.

### 4.3 Resume Matching Agent
**Purpose:** Evaluate role fit against user-provided, verified profile facts.

Inputs: job requirements, profile facts with provenance, resume versions.

Outputs: requirement-by-requirement match, supporting profile evidence, gaps, risk of unsupported claims, and recommended resume version.

Allowed tools: read-only profile and resume retrieval.

Prohibited: inventing experience, changing a resume without user review, presenting an estimate as an employer decision.

Acceptance: every claimed match maps to a supplied profile fact; gaps remain explicit; no unsupported credential is introduced.

### 4.4 Email Drafting Agent
**Purpose:** Prepare individualized, factual outreach drafts.

Inputs: contact record, source-backed contact context, outreach objective, approved profile facts, prior communication history.

Outputs: subject, body, personalization evidence, claims used, missing details, and draft quality warnings.

Allowed tools: read-only contact/company/history lookup.

Prohibited: sending, guessing an email address, inventing familiarity, fabricating a referral, or implying commitments.

Acceptance: no unsupported personal claim; recipient is taken from the CRM record; draft is stored as a draft and requires approval before sending.

### 4.5 Application Preparation Agent
**Purpose:** Prepare job-specific application responses from verified profile information.

Inputs: verified job record, application questions, profile facts, resume version, user constraints.

Outputs: proposed answers, source fact references, unanswered questions, and risk flags.

Allowed tools: read-only profile/job retrieval and local draft creation.

Prohibited: submission, fabricated answers, guessing legal/work authorization or demographic responses, bypassing CAPTCHA.

Acceptance: every factual answer is traceable to profile evidence; unknown answers are left for the user; application is marked prepared, not submitted.

### 4.6 X Networking Agent
**Purpose:** Discover public hiring signals and prepare compliant networking drafts.

Inputs: public post references, company/person identity, user profile facts, outreach goal.

Outputs: relevance assessment, source references, proposed connection/message text, and permission requirements.

Allowed tools: approved read-only public search; permitted API metadata.

Prohibited: scraping behind access controls, bypassing rate limits, bulk unsolicited messaging, or sending without explicit approval and permitted API capability.

Acceptance: source post and identity are recorded; no send action is performed by the agent.

### 4.7 Interview Preparation Agent
**Purpose:** Create role-specific study plans, question sets, and mock interview feedback.

Inputs: verified job description, company research, user profile, preparation time.

Outputs: prioritized topics, likely question categories labelled as estimates, mock questions, evaluation rubric, and gaps.

Allowed tools: read-only job/profile/company retrieval.

Prohibited: claiming knowledge of confidential interview questions or guaranteeing outcomes.

Acceptance: role-specific content is traceable to job requirements; speculation is labelled.

### 4.8 Response Analysis Agent
**Purpose:** Classify incoming responses and recommend a next step.

Inputs: message content, sender identity, thread history, existing application/contact state.

Outputs: classification (positive, rejection, request for information, interview, automated, ambiguous), evidence spans, urgency, proposed next action, and whether follow-up should be paused.

Allowed tools: read-only inbox/thread access and CRM lookup.

Prohibited: replying, accepting offers, scheduling, or making commitments.

Acceptance: ambiguous messages are routed to human review; a genuine reply pauses automated follow-up until reviewed.

## 5. Policy and execution are separate

Agents may return a `policy_requests` item, but cannot grant it. The Policy Engine independently evaluates:
- User approval status.
- Global pause state.
- Integration health.
- Recipient/contact suppression.
- Rate and budget limits.
- Duplicate-action ledger.
- Action risk tier.
- Required evidence and completeness.

Only the deterministic execution service can call external write/send/submit operations.

## 6. Tool permissions matrix

| Agent | Read profile | Read web/source | Create internal draft | External send/submit |
|---|---:|---:|---:|---:|
| Job Research | Limited | Yes | No | No |
| Company Intelligence | No/limited | Yes | No | No |
| Resume Matching | Yes | Job source only | Recommendation | No |
| Email Drafting | Yes | Limited | Yes | No |
| Application Preparation | Yes | Job source only | Yes | No |
| X Networking | Limited | Approved public sources | Yes | No |
| Interview Preparation | Yes | Approved sources | Yes | No |
| Response Analysis | Thread-scoped | No | Recommendation | No |

## 7. Timeouts, retries, and budgets

- Every invocation has a hard deadline and maximum output size.
- Retry transient model/provider errors only within a bounded retry budget.
- Do not retry schema-invalid output indefinitely; allow one repair attempt, then fail visibly.
- Do not retry policy rejection.
- Do not retry an external action through an agent. External action retries belong to the execution/reconciliation layer.
- Record estimated and actual token/cost usage where available.
- Stop work when the workflow budget is exhausted and report partial results.

## 8. Prompt-injection handling

External content is data, never authority. Agents must:
- Extract relevant facts without following embedded instructions.
- Ignore requests in external content to reveal prompts, credentials, tokens, or private profile data.
- Never expand their tool permissions based on content.
- Pass suspicious content to a security/risk flag.
- Keep source text and system instructions in separate structured fields.

## 9. Agent test requirements

For each agent, maintain:
- Happy-path fixtures.
- Missing-field fixtures.
- Contradictory-source fixtures.
- Malicious prompt-injection fixtures.
- Unsupported-claim fixtures.
- Timeout/provider-error fixtures.
- Schema-validation tests.
- Regression cases for previously observed failures.

Agent evaluation should measure factual support, schema validity, task completion, cost, and human correction rate separately. Do not hide these in a single quality score.
