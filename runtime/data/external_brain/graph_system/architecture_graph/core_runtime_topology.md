# Core Runtime Topology
## Tags: [graph, topology, architecture, runtime]
## Source: local_repo
## Date: 2026-04-04

## Summary
Topology map for the core runtime system. Use this when reasoning about how requests move through the system and which components are on the critical path.

## Entities
- `main.py`
- `apps/cli.py`
- `apps/api.py`
- `ecosystem/runtime/orchestrator.py`
- `ecosystem/cognition/intent.py`
- `ecosystem/memory/knowledge.py`
- `ecosystem/memory/library.py`
- `ecosystem/llm/client.py`
- `ecosystem/execution/runner.py`
- `ecosystem/execution/safety.py`
- `ecosystem/observability/events.py`
- `ecosystem/config/settings.py`

## Relationships
- `main.py` launches `apps/cli.py`.
- `apps/cli.py` and `apps/api.py` both call `ecosystem/runtime/orchestrator.py`.
- `ecosystem/runtime/orchestrator.py` depends on `intent.py`, `knowledge.py`, `client.py`, and `events.py`.
- `knowledge.py` depends on `library.py`.
- `runner.py` depends on `safety.py`.
- `client.py`, `knowledge.py`, and `events.py` depend on `settings.py`.

## Applications
- Use this graph to answer topology questions.
- Use this graph when estimating impact radius of a runtime change.
