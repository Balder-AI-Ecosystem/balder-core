# Core Runtime Dependencies
## Tags: [graph, dependency, runtime, system]
## Source: local_repo
## Date: 2026-04-04

## Summary
Dependency graph for the core runtime path. This is the main reference for what each critical module relies on.

## Dependency Edges
- `apps/cli.py` -> `ecosystem/runtime/orchestrator.py`
- `apps/api.py` -> `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/orchestrator.py` -> `ecosystem/cognition/intent.py`
- `ecosystem/runtime/orchestrator.py` -> `ecosystem/memory/knowledge.py`
- `ecosystem/runtime/orchestrator.py` -> `ecosystem/llm/client.py`
- `ecosystem/runtime/orchestrator.py` -> `ecosystem/observability/events.py`
- `ecosystem/memory/knowledge.py` -> `ecosystem/memory/library.py`
- `ecosystem/memory/library.py` -> `ecosystem/config/settings.py`
- `ecosystem/llm/client.py` -> `ecosystem/config/settings.py`
- `ecosystem/observability/events.py` -> `ecosystem/config/settings.py`
- `ecosystem/execution/runner.py` -> `ecosystem/execution/safety.py`

## Applications
- Use this graph when tracing breakage.
- Use this graph when deciding which module changes will ripple into runtime behavior.
