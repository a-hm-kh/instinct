# Trusted task execution

Instinct's task runner dispatches durable queue records only through routes
registered by trusted application startup code. A task payload contains data;
it cannot choose its agent identity, adapter, operation, or handler.

## Execution rules

- Every task type must have an explicit `TaskRoute`.
- The route binds one configured agent identity to one registered adapter
  operation. Revoked or unknown agents fail closed.
- Read-only operations execute through the principal adapter registry.
- Side-effecting operations require an owner approval bound to the exact
  action, adapter, requester principal, and payload digest.
- The approval is consumed before the handler runs. A consumed approval cannot
  be replayed, including after a process interruption.
- The runner does not retry automatically. Failed tasks remain visible and can
  be explicitly requeued within their configured attempt limit.
- Results and errors are persisted in the existing task record.

## Crash and delivery semantics

SQLite and an external service cannot participate in one atomic transaction.
If a remote service accepts a side effect and the process stops before the
task is marked successful, the outcome is uncertain. Instinct must not claim
exactly-once delivery.

For gated side effects, the one-time approval is consumed before the handler
call. After an interrupted execution, recovery may requeue the task, but the
old approval cannot authorize another call. The owner must reconcile the
remote outcome and issue a fresh approval before another attempt. This favors
avoiding duplicate side effects over automatic availability.

For read-only work, bounded retry is safe subject to the handler's own
semantics. Provider-side idempotency keys should be added when a future
integration supports them.

## Current limitations

This is an in-process orchestration boundary, not a sandbox against arbitrary
code in the same Python process. Routes and adapter handlers are trusted code.
There is not yet a background worker service, cross-process lease/heartbeat,
web dashboard, real external connector, or automatic uncertain-outcome
reconciliation. The owner approval path remains explicit and no external
integration is enabled by this change.
