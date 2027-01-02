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

## Lease and heartbeat semantics

After a task is claimed, TaskRunner starts a dedicated background heartbeat
thread. It renews the lease approximately every one-third of the configured
lease duration (with a 50 ms minimum interval) while the handler is running.
The heartbeat thread is stopped and joined when handler execution returns.
If renewal fails because the lease has expired, been reclaimed, or can no
longer be updated, the old worker must not finalize the task: the fencing
token and current lease owner are checked by the database when finalizing.

A heartbeat cannot stop a handler that is already executing. If a handler
continues after losing its lease, it may still perform an external side effect;
fencing only prevents stale local task-state finalization. Use provider-side
idempotency keys and reconciliation where available.

## Side-effect semantics

SQLite and an external service cannot participate in one atomic transaction.
If a provider accepts an operation and the process stops before local success
is persisted, the result is uncertain. Instinct does not claim exactly-once
delivery. Side-effect approvals are consumed before invocation; after uncertain
outcomes the owner must reconcile and authorize a fresh attempt. Provider-side
idempotency keys should be used whenever supported.

## Limitations

The included supervisor restarts worker loops within the current Python
process; OS-level crash recovery still requires a service manager. Heartbeat
renewal depends on the process and database remaining responsive. SQLite on
network filesystems is not supported.
