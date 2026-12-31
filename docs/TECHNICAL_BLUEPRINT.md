# Instinct — Technical Blueprint (v0.1)

## 1. Product objective

Build a local-first operating system that helps discover, evaluate, build, launch, and manage a portfolio of commercially viable ventures. The system must distinguish technical completion from verified market demand and actual profitability.

The long-term target is five genuinely profitable and stable projects. This is a target, not a guaranteed outcome. Once five projects meet explicit stability criteria, opportunity discovery changes from continuous expansion to portfolio management.

## 2. Runtime architecture

### Central agent
One shared model runtime. The agent receives a task, loads one skill profile, uses only the tools permitted for that task, and returns a structured result. Skills are roles/configurations, not separately running agents.

### Core services
- Orchestrator: schedules and advances tasks.
- Skill registry: versioned role instructions, tool grants, and output contracts.
- Memory service: durable facts, decisions, lessons, and references.
- Project registry: ventures, stages, evidence, and decisions.
- Audit service: append-only record of actions and approvals.
- Policy engine: validates permissions and approval requirements.
- Local UI: status, tasks, projects, approvals, logs, and configuration.

### Optional modules
Social/content production is disabled by default and must not load heavy models unless the owner explicitly enables it.

## 3. Initial skill profiles

1. Executive / prioritization
2. Opportunity research
3. Market analysis
4. Business strategy
5. Project management
6. Software development
7. Product design
8. Quality assurance
9. Growth and marketing
10. Sales operations
11. Customer support
12. Finance
13. Audit and risk
14. Knowledge management

These profiles share the central model runtime and are invoked sequentially or through bounded review steps.

## 4. Task lifecycle

`queued → running → waiting_approval / blocked / completed / failed / cancelled`

Requirements:
- Persist every task and state transition.
- Use idempotency keys to prevent duplicate execution.
- Limit retries and record retry reasons.
- Recover interrupted tasks safely after restart.
- Never mark a task complete without its acceptance checks.
- Record tool calls and outputs in the audit log.

## 5. Venture lifecycle

`discovered → researching → validated_for_experiment → building → testing → launch_validation → revenue_generating → stable_profitable`

Alternative terminal state: `closed`.

A venture can be paused or closed with documented evidence and a reason. A venture is not stable-profitable merely because it has revenue.

## 6. Financial and approval boundaries

The system may calculate, forecast, reconcile, and recommend. Owner approval is required before:
- Spending money or starting a paid subscription.
- Transferring, withdrawing, or committing funds.
- Signing or accepting contracts or legally binding terms.
- Publishing sensitive claims or launching actions with material legal or reputational risk.
- Accessing or processing personal data beyond approved scope.

Revenue, gross margin, operating costs, taxes/fees, reserves, and reinvestment must be tracked separately. Profit must not be inferred from revenue.

## 7. Local-first and resource constraints

- Target the existing laptop: Intel i5-1334U, 16 GB RAM, integrated graphics.
- Start with one small local model and benchmark before adoption.
- Do not load multiple models concurrently.
- Use SQLite initially; keep storage interfaces replaceable.
- Avoid image/video generation in the initial runtime.
- Network access is required for many research, sales, hosting, and platform integrations; local-first does not mean internet-free.
- The system cannot provide continuous hosted services while the laptop is powered off.

## 8. Proposed repository layout

```text
instinct/
  docs/
    TECHNICAL_BLUEPRINT.md
  src/
    instinct/
      core/
      skills/
      memory/
      projects/
      policy/
      audit/
      adapters/
      ui/
  tests/
  data/                 # runtime data; gitignored
  .env.example
  .gitignore
  pyproject.toml
  README.md
```

## 9. Definition of stable and profitable

A venture may be promoted only after a configurable observation period with evidence for:
- Positive net operating profit after attributable costs and fees.
- Repeatable demand, not a single exceptional sale.
- Reliable delivery and acceptable support burden.
- Cash-flow resilience and an appropriate reserve.
- No unresolved critical legal, platform, security, or operational risks.
- Independent audit review of the evidence.

Thresholds and observation period must be configurable and approved by the owner before real ventures are assessed.

## 10. Initial acceptance criteria

- Application starts locally without paid services.
- Database initializes from migrations/schema versioning.
- Tasks survive process restart without silent loss.
- Duplicate task submissions are rejected or safely deduplicated.
- Unauthorized actions are blocked and logged.
- Approval-gated actions cannot execute without recorded approval.
- Skill profiles load from versioned local files.
- Tests cover task transitions, recovery, permissions, and audit records.

## 11. Build sequence

1. Repository hygiene, Python package, configuration, and tests.
2. SQLite schema and repositories.
3. Task engine, idempotency, retries, and recovery.
4. Policy and audit layers.
5. Skill registry and central agent interface.
6. Opportunity and venture workflow.
7. Local control panel.
8. Integrations, only when individually justified and approved.

## 12. Explicit uncertainty

Commercial success, customer acquisition, and the five-venture target cannot be guaranteed by software. External integrations may require accounts, credentials, permissions, and sometimes costs. Any such dependency must be disclosed before activation.


## 13. Memory, audit, and approval implementation boundary

The current code includes persistent memory records with provenance and confidence, approval request storage, and a system audit event log. These are foundational repositories only. No external action executor is connected yet, so the presence of an approved record must not be treated as an enforced security boundary until the policy middleware is implemented and tested.

Required next step: centralize action authorization in a policy service and make every tool adapter call it before execution. Tests must prove that pending and rejected requests cannot reach an adapter, and that approvals are bound to the exact action payload and expire or become invalid if that payload changes.


## 14. Approval enforcement design (before external execution)

The approval repository is not an authorization boundary by itself. The next implementation must introduce a single execution gate used by every adapter that can cause an external or irreversible effect.

### Approval binding
- Canonicalize the complete action payload using deterministic JSON serialization and calculate a SHA-256 digest.
- Bind each approval to the exact action type, payload digest, creation time, expiry time, and a one-time-use state.
- At execution time, recompute the digest and require an exact match. A changed recipient, amount, destination, message, file target, or other payload field requires a new approval.
- Consume the approval atomically in the same database transaction that verifies its status and binding. A consumed approval must never authorize a second execution.
- Pending, rejected, expired, missing, mismatched, or already-consumed approvals must fail closed.

### Identity and permissions
- Define explicit capabilities such as research, local_file_write, publish, send_message, spend_money, manage_credentials, and accept_contract.
- Default deny: an actor receives no capability unless it is explicitly granted.
- Approval decisions must be made by an authenticated owner identity. A caller-provided string such as `decided_by="owner"` is not authentication and must never be trusted as proof of identity.
- Until a real local owner-authentication mechanism exists, the approval workflow must be treated as a development primitive and must not authorize real external actions.
- The agent must not approve its own requests. Separate request creation from owner decision authority.

### Adapter boundary
- All side-effecting adapters must call the same execution gate immediately before performing the action.
- No adapter may offer a bypass path that directly invokes the external service.
- Read-only research and local computation may use narrower capabilities, but file writes, publication, outbound messages, purchases, payments, contracts, and credential changes require explicit policy classification.
- Record authorization result, actor identity, action type, payload digest, approval ID, and execution outcome in the audit trail. Do not write secrets or full sensitive personal data to logs.

### Required tests before merging enforcement code
The complete test suite must cover approved execution, pending/rejected/expired denial, wrong-action denial, payload-tampering denial, replay/second-use denial, unauthorized approver denial, default-deny behavior, concurrent consumption, and audit records for both allowed and denied attempts. No tests may be skipped. Enforcement code must not be described as validated until the entire suite has run successfully.


## 15. Initial local owner-authentication core

The first owner-authentication service is implemented in `src/instinct/auth/owner_auth.py`:

- One-time owner bootstrap with a minimum 12-character password.
- scrypt password hashing; plaintext passwords are never stored.
- Random bearer session tokens with only SHA-256 hashes persisted.
- Configurable session TTL (12 hours by default), single-session revocation, and revoke-all.
- Persistent failed-login tracking and temporary lockout.
- Trusted owner principal resolution from a valid, unexpired, non-revoked session.

This is a core service, not a finished login interface. It is not yet connected to the policy/adapter runtime and does not provide browser CSRF protection, secure-cookie handling, recovery, or HTTP middleware. The adapter registry still accepts actor strings from its caller. Do not enable real integrations or external side effects until authenticated principal propagation and owner-only approval decisions are enforced end-to-end and tested.
