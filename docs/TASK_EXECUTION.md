# Trusted task execution

Routes are trusted startup configuration. Task payloads cannot select
identities, adapters, operations, or handlers. Workers claim tasks through an
atomic priority queue lease; completion is fenced by worker identity and a
monotonically increasing lease token.

## Scheduling and retries
Tasks carry integer priority (higher first), then FIFO creation ordering.
Idempotency keys deduplicate queue insertion. Attempts are bounded. Expired
leases are reclaimed or failed after the configured attempt budget. A stale
worker cannot finalize a task after a newer claim has advanced its token.

## Side-effect semantics
SQLite and an external service cannot participate in one atomic transaction.
If a provider accepts an operation and the process stops before local success
is persisted, the result is uncertain. Instinct does not claim exactly-once
delivery. Side-effect approvals are consumed before invocation; after uncertain
outcomes the owner must reconcile and authorize a fresh attempt. Provider-side
idempotency keys should be used whenever supported.

## Limitations
The included supervisor restarts worker loops within the current Python
process; OS-level crash recovery still requires a service manager. Heartbeats
are renewed between task polls, not during a long-running handler. A handler
can continue after lease expiry; fencing prevents stale database finalization
but cannot reverse a remote effect already performed.
