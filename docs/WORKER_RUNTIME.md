# Continuous worker runtime — reliability v2

The worker consumes a prioritized SQLite queue using atomic leases and fencing tokens.

## Scheduling and claims
- Higher integer priority runs first; equal priorities are FIFO by creation time.
- Claiming is serialized with SQLite write locking and increments a fencing token.
- A claim has an expiry and heartbeat. Only its current owner/token may finalize it.
- Expired leases are reclaimed; attempts are bounded and exhausted tasks fail.
- Idempotency keys deduplicate queue insertion, not remote side effects.

## Monitoring and restart
WorkerLoop exposes a health snapshot: started state, worker ID, last poll
heartbeat, last error, and completed count. WorkerSupervisor restarts a failed
worker loop with a bounded restart count and delay. It is an in-process thread
supervisor, not an OS process manager; machine/process crash recovery still
requires systemd, Windows Task Scheduler, or another service manager.

## Failure semantics and limits
A stale worker is fenced from writing a result after a newer claim advances
the token. This cannot cancel a handler already executing. The runner renews active leases on a background heartbeat thread. If the
heartbeat cannot renew a lease, the stale handler is fenced from finalizing
local task state, but it may still be executing and cannot be forcibly undone. SQLite on network filesystems
is not supported. Do not claim exactly-once remote delivery.
