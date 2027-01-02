# Continuous local worker

`WorkerLoop` adds a small, single-process polling lifecycle around the
existing durable `TaskRunner`.

## Lifecycle

- Call `start()` once. By default it recovers records left in `running`
  after a previous process interruption.
- Call `run_once()` to process at most one queued task.
- Call `run_forever(stop_event)` to poll continuously. When the queue is
  empty it waits for the configured interval; the wait is interruptible.
- Call `stop()` to stop the lifecycle. It does not kill a handler already
  executing; the caller should set the stop event and allow in-flight work to
  finish before stopping the process.

## Safety and limitations

- This version is designed for exactly one worker process per SQLite database.
  Multi-process leases, heartbeats, and stale-worker fencing are not present.
  Do not run multiple independent worker services against the same database.
- Task status transitions are serialized by SQLite. This protects task claims
  from ordinary concurrent transitions, but is not a distributed lease.
- Recovery requeues interrupted tasks within their attempt budget. A side
  effect whose remote outcome is uncertain still requires owner reconciliation
  and a fresh approval; a consumed approval cannot be replayed.
- The worker does not create external integrations, background OS services,
  or autonomous spending/publishing permissions.
- The worker is an in-process Python component. A production service manager,
  authenticated local control API, process-level isolation, and multi-process
  coordination remain future work.


## Shutdown and queue safety hardening

- `stop()` sets an internal event used by the idle wait, so a stop request
  wakes the worker promptly instead of waiting for the full polling interval.
- The lifecycle state is read and written under a lock.
- A queued task with no trusted route is marked failed with an auditable error;
  it no longer remains at the head of the queue and blocks every later task.
- The worker remains single-process per SQLite database. This release does not
  implement cross-process leases, heartbeats, or stale-worker fencing.
- Recovery of interrupted running tasks is not proof that a remote side effect
  did not happen. Gated side effects require owner reconciliation and a fresh
  approval because the previous approval was consumed before invocation.
