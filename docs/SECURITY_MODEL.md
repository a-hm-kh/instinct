# Instinct Security Model (v0.1)

## Status and scope

This document defines the minimum security contract for the first local-first runtime. It is a design specification, not a claim that the controls are implemented. Until enforcement code, owner authentication, and the complete test suite are in place, Instinct must not perform real-world side effects autonomously.

Security objective: prevent an agent, task, adapter, or malformed/stale approval record from performing an action beyond the owner's explicit authorization.

## 1. Trust boundaries

Treat each of the following as untrusted unless verified by the receiving boundary:

- Model output, including tool arguments and claims that approval was granted.
- Task payloads restored from the database.
- Text or structured content returned by websites, customers, and external services.
- Caller-supplied actor names, role names, approval IDs, and timestamps.
- Local files that can be modified outside the application.
- Previously approved requests whose payload or context may have changed.

The model is a planner, not an authority. It cannot grant itself capabilities, authenticate the owner, or convert a recommendation into permission.

## 2. Capability model

Use explicit, narrow capabilities. Initial capability identifiers:

| Capability | Intended scope | Default |
|---|---|---|
| `research.read` | Read public information through approved read-only adapters | Deny |
| `memory.read` | Read permitted internal memory | Deny |
| `memory.write` | Add or update non-secret operational memory | Deny |
| `project.write` | Change venture/project records | Deny |
| `task.manage` | Enqueue, cancel, or advance permitted tasks | Deny |
| `file.read` | Read files inside configured workspace roots | Deny |
| `file.write` | Create or modify files inside configured workspace roots | Deny |
| `message.send` | Send an outbound message to an external recipient | Deny + owner approval |
| `content.publish` | Publish externally visible content | Deny + owner approval |
| `money.spend` | Create a paid commitment or purchase | Deny + owner approval |
| `money.transfer` | Transfer or withdraw funds | Deny + owner approval |
| `contract.accept` | Accept terms or create a binding commitment | Deny + owner approval |
| `credentials.manage` | Create, reveal, rotate, or revoke credentials | Deny + owner approval |

No wildcard grants. Unknown capability names must be rejected. A role is a named bundle of explicit capabilities, not an implicit trust level. The owner role is not automatically equivalent to an authenticated owner session.

## 3. Action classification

Every adapter operation must declare:

- Stable action type.
- Required capability.
- Whether it has external side effects.
- Whether owner approval is required.
- The exact payload schema and destination.
- Idempotency/replay behavior.
- What evidence is recorded after execution.

Unknown or unclassified operations fail closed. A read-only label supplied by the model is not sufficient; classification belongs to trusted adapter code.

## 4. Approval contract

An approval request must bind to:

- Action type and adapter identifier.
- Canonical payload digest (SHA-256).
- Requesting principal and authenticated owner decision principal.
- Creation and expiry timestamps.
- A unique approval identifier.
- A one-time consumption state.

Canonicalization must be deterministic and schema-aware. Reject unsupported values, non-finite numbers, ambiguous encodings, and unknown fields. Do not silently normalize meaningful values such as recipient addresses, amounts, currency, URLs, or message text.

Approval lifecycle:

`pending → approved → consumed`
or
`pending → rejected / expired`

No transition out of a terminal state. The executor must verify status, expiry, action type, adapter, and payload digest immediately before execution. Consumption must be atomic to prevent concurrent reuse. A failed authorization must never call the adapter.

Important limitation: a local SQLite transaction cannot make a remote side effect and local approval consumption one atomic distributed transaction. Adapters therefore need idempotency keys and explicit outcome states such as `authorized`, `dispatching`, `confirmed`, and `unknown_outcome`. If a network failure leaves the remote outcome unknown, do not blindly retry a payment, message, or publication. Reconcile with the provider or require owner review.

## 5. Owner authentication

A string such as `decided_by="owner"` is audit metadata, not proof of identity. The initial local owner-authentication core is implemented in `src/instinct/auth/owner_auth.py`:

- One-time owner bootstrap, protected by a SQLite write transaction.
- Password hashing with Python's scrypt implementation; only a random salt and derived hash are stored.
- High-entropy bearer session tokens; only SHA-256 token hashes are stored.
- Configurable session expiry, single-session revocation, and revoke-all support.
- Persistent failed-login counters and temporary lockout.
- Authentication returns the trusted principal identifier `owner`; malformed, expired, and revoked tokens fail closed.

A trusted principal foundation has now been added in `src/instinct/auth/identity.py`:

- Principal construction requires an internal issuer seal; ordinary model/tool arguments cannot create a valid principal through the public constructor.
- Owner principals are issued only after a live session is checked and carry a session identifier derived from the stored token hash.
- Agent principals are issued from a trusted, preconfigured grant map; callers cannot supply capabilities at issuance time.
- Agent grants cannot contain owner approval/admin capabilities, and the registry supports revocation.

This is an in-process application boundary, not a sandbox against arbitrary Python code running inside the same process. The execution gate and adapter registry have not yet been migrated to require these principal objects, so the new identity foundation does not yet close the caller-supplied actor-string path.

This is not yet a complete owner-facing security system. There is no recovery flow, browser UI, secure-cookie integration, CSRF middleware, or rate-limiting at an HTTP boundary. The owner-authentication service is not yet wired into `ExecutionGate` or `AdapterRegistry`; the registry still accepts caller-supplied actor strings. No real external side effects may be enabled until trusted session-to-principal wiring, owner-only approval decisions, complete adapter call-site migration, and end-to-end security tests are implemented.

The agent cannot approve, impersonate, or reset the owner identity. Local filesystem/database access remains a trust boundary: an attacker with write access to the application data can tamper with local state.

## 6. Audit requirements

Record both allowed and denied attempts, including:

- Authenticated actor/principal identifier.
- Action type, adapter, capability, and resource reference.
- Payload digest, not secret payload contents.
- Approval ID and decision state where applicable.
- Decision reason code.
- Execution correlation/idempotency ID.
- Timestamp and final/unknown outcome.

Never log passwords, API keys, access tokens, payment details, or unnecessary personal data. An append-only application API is not tamper-proof against a user with direct database/file access; describe it as append-only at the application layer, not immutable.

## 7. Workspace and secret handling

- Restrict file operations to explicitly configured workspace roots.
- Resolve paths and reject traversal, symlink escapes, and writes outside the workspace.
- Never commit secrets, local databases, logs containing personal data, or credential files.
- Keep credentials outside model prompts and ordinary task payloads.
- Do not expose secrets in exceptions, audit details, or generated reports.
- External integrations must be disabled until their scopes and permissions are reviewed.

## 8. Required security test matrix

The complete test suite must include, at minimum:

1. No capability grant means denial.
2. Unknown capability and unknown action type mean denial.
3. Wrong role/capability means denial.
4. Pending, rejected, expired, missing, and consumed approvals mean denial.
5. Wrong action type, adapter, or payload digest means denial.
6. Any payload alteration after approval means denial.
7. An agent cannot act as the owner or approve its own request.
8. Concurrent attempts cannot consume one approval twice.
9. A denied attempt never invokes the adapter.
10. A successful authorization records a matching audit event.
11. Denied attempts are also audited without leaking secrets.
12. A remote timeout produces an unknown outcome and does not trigger an unsafe blind retry.
13. Workspace path traversal and symlink escape attempts are denied.
14. Full test suite runs without skips before merge.

Tests must use fake adapters and temporary databases. No test may contact real customers, publish content, spend money, transfer funds, or accept contracts.

## 9. Rollout gates

- Gate A: policy and approval logic implemented with unit and concurrency tests.
- Gate B: owner authentication implemented and security-reviewed.
- Gate C: adapter boundary enforced; tests prove no bypass path exists.
- Gate D: sandbox integration tests pass with fake/test providers.
- Gate E: owner explicitly enables one integration and reviews its exact scopes.

Until Gate E, real external side effects remain disabled. A successful unit test suite alone does not establish that the overall system is secure.


## Principal-enforced execution prototype

A new principal-enforced boundary has been added in
`src/instinct/policy/principal_execution.py`, with a matching registry in
`src/instinct/adapters/principal_registry.py`. These APIs accept trusted
`Principal` instances rather than actor-name strings. Agent capabilities are
taken from the configured `AgentIdentityRegistry`; owner approval requires a
live owner principal revalidated by `OwnerAuth`. Agent revocation and owner
session revocation are checked at the boundary, and approvals remain bound to
the requesting agent, action, adapter, and exact payload digest.

This is an incremental security implementation, not yet a complete migration:
the older `ExecutionGate` and `AdapterRegistry` APIs still exist and retain
their caller-supplied actor-string interface. Production adapter call sites
have not been migrated, and no external side effects are enabled by this
change. The legacy path must be removed or made unusable before claiming that
the caller-supplied actor path is closed. The new boundary also remains an
in-process control, not a sandbox against arbitrary code in the same process.


## Legacy actor-string API shutdown

The legacy `ExecutionGate`, `AdapterRegistry`, and standalone
`ApprovalStore` interfaces have now been made fail-closed. Their compatibility
symbols remain importable where needed, but construction or authorization
attempts raise `PermissionError`; they cannot execute handlers or approve
requests. The package-level adapter exports now point to
`PrincipalAdapterRegistry` and `PrincipalAdapterOperation`.

The supported execution path is now the principal-enforced implementation:
`PrincipalExecutionGate` plus `PrincipalAdapterRegistry`. This closes the
specific legacy API bypass within the current Python package surface. It does
not prove that arbitrary application code cannot call a handler directly, and
it is not a process sandbox. No production external adapters are registered
yet. Before any real integration is enabled, all future handlers must be
registered only through the principal registry, remain private to trusted
application code, and pass end-to-end tests with fake providers.


## Trusted security runtime composition

The supported security services are now assembled by
`instinct.runtime.security.build_security_runtime`. Trusted application
startup supplies the local database path and the fixed agent capability map.
The composition root connects:

- `OwnerAuth` for owner bootstrap, login, and session-bound principals.
- `AgentIdentityRegistry` for configured agent principals and revocation.
- `PrincipalExecutionGate` for exact-payload, one-time owner approvals.
- `PrincipalAdapterRegistry` for capability-checked adapter invocation.

The model must not choose the capability map, construct handlers, or alter
startup configuration. The runtime exposes service objects to trusted Python
application code; it is not a sandbox against malicious code in the same
process. This composition layer does not register real external integrations
or activate any external side effects. Tests use fake handlers only.
