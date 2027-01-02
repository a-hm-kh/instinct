# Continuous worker runtime — reliability v2

The worker consumes a prioritized SQLite queue using atomic leases and fencing
tokens.

## Scheduling and claims

- Higher integer priority runs first; equal priorities are FIFO by creation time.
- Claiming is serialized with SQLite write locking and increments a fencing token.
- A claim has an expiry and heartbeat. Only its current owner and token may finalize it.
- Expired leases are reclaimed; attempts are bounded and exhausted tasks fail.
- Idempotency keys deduplicate queue insertion, not remote side effects.

## Lease heartbeat

TaskRunner starts a dedicated background thread after a task is claimed. The
thread renews the lease approximately every one-third of the configured lease
duration, with a 50 ms minimum interval, for the duration of handler execution.
It is stopped and joined when the handler returns. If renewal fails, the
worker has lost authority to finalize the task. Database finalization checks
the current lease owner, fencing token, and expiry.

The heartbeat does not cancel a handler that is already running. A handler
that continues after lease loss may still perform an external side effect,
although its stale result cannot be committed as the task's current result.

## Monitoring and restart

WorkerLoop exposes a health snapshot containing started state, worker ID,
last poll heartbeat, last error, and completed count. WorkerSupervisor
restarts a failed worker loop with a bounded restart count and delay. It is an
in-process thread supervisor, not an OS process manager; machine or process
crash recovery still requires systemd, Windows Task Scheduler, or another
service manager.

## Failure semantics and limits

A stale worker is fenced from writing a result after a newer claim advances
the token. This does not undo a remote effect already performed. Heartbeat
renewal depends on the Python process and SQLite database remaining responsive.
SQLite on network filesystems is not supported. Do not claim exactly-once
remote delivery.
