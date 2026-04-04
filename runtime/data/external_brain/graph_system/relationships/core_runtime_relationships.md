# Core Runtime Relationships
## Tags: [graph, relationships, runtime, dependencies]
## Source: local_repo
## Date: 2026-04-04

## Summary
Relationship list for the core runtime system.

## Relationship Edges
- `apps/cli.py` calls `ecosystem/runtime/orchestrator.py`
- `apps/api.py` calls `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/orchestrator.py` calls `ecosystem/cognition/intent.py`
- `ecosystem/runtime/orchestrator.py` calls `ecosystem/memory/knowledge.py`
- `ecosystem/runtime/orchestrator.py` calls `ecosystem/llm/client.py`
- `ecosystem/runtime/orchestrator.py` emits to `ecosystem/observability/events.py`
- `ecosystem/memory/knowledge.py` wraps `ecosystem/memory/library.py`
- `ecosystem/llm/models.py` reads role names from `ecosystem/config/settings.py`
- `ecosystem/execution/runner.py` checks `ecosystem/execution/safety.py`
- `ecosystem/observability/events.py` writes to `runtime/logs/events.jsonl`
