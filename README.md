# Instinct

Instinct is a locally managed autonomous venture operating system.

## Current direction

- One central reasoning agent with specialized skill profiles.
- Persistent SQLite-backed memory and operational records.
- Durable task queue with bounded retries and restart recovery.
- Explicit permissions, audit logs, and owner approval gates.
- Opportunity research, validation, project delivery, and portfolio operations.
- Optional social/content capabilities remain disabled until explicitly enabled.

## Non-goals for the first milestone

- No multi-model or 14-agent runtime.
- No local image/video generation.
- No paid APIs or services by default.
- No autonomous spending, financial transfers, contracts, or legally binding actions.

## Development status

The first runtime foundation and venture registry are implemented. Their local automated tests pass; broader agent capabilities remain unimplemented.

## First milestone

Establish the technical blueprint, Python project skeleton, configuration model, SQLite schema, task lifecycle, and a minimal test suite.


## First implementation slice

The initial local runtime foundation now includes:

- Python package configuration (Python 3.11+).
- Environment-backed local data directory configuration.
- SQLite schema with task and audit-event tables.
- Persistent task queue primitives with idempotent enqueue, guarded lifecycle transitions, attempt limits, and restart recovery.
- Automated tests for deduplication, lifecycle rules, and recovery.

### Local setup

```bash
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
python -m pip install -e ".[dev]"
python -m pytest
```

The runtime is still an early foundation: no autonomous agent, model integration, opportunity research, external actions, or dashboard is implemented yet.


## Venture registry slice

A persistent venture registry now records ventures, guarded lifecycle transitions, closure reasons, and supporting evidence. The system does not automatically declare a venture profitable: the stable-profitable stage is currently a controlled lifecycle state, not an automated financial verdict.


## Governance and memory slice

The next foundation layer adds:

- Persistent memory records with category, source, confidence, search, and archive/supersede states.
- Owner approval request storage for actions that require explicit consent.
- An audit event writer and reader for system-level actions.
- Tests covering validation, memory lifecycle, approval decisions, and audit records.

Important boundary: these are storage primitives. They do not yet intercept or authorize real external actions. The future policy enforcement layer must require an approved request before any gated action can execute.
