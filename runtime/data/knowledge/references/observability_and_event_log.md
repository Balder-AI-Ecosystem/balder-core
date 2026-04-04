# Observability And Event Log
## Tags: [observability, events, logs, runtime]
## Source: local_repo
## Date: 2026-04-04

## Summary
Runtime observability is currently centered on `ecosystem/observability/events.py`, which writes turn metadata into `runtime/logs/events.jsonl`.

## Key Concepts
- `emit_event(...)` appends JSON lines to the event log.
- `turn_completed` includes the user message, mode, intent, selected model, and number of knowledge hits.
- This is the current built-in runtime trace for completed turns.

## Applications
- Use this reference when verifying whether a turn completed.
- Use this reference when auditing runtime behavior after changes.
