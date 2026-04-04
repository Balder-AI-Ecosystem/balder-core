# Runtime Operational Flow
## Tags: [graph, flow, runtime, control_flow]
## Source: local_repo
## Date: 2026-04-04

## Summary
Operational control-flow map for a runtime turn.

## Flow
1. User enters through `main.py` -> `apps/cli.py` or directly through `apps/api.py`.
2. Entry point sends the request to `ecosystem/runtime/orchestrator.py`.
3. Orchestrator calls `ecosystem/cognition/intent.py`.
4. Orchestrator calls `ecosystem/memory/knowledge.py` if knowledge is needed.
5. `knowledge.py` uses `ecosystem/memory/library.py` to search local and external roots.
6. Orchestrator picks a model through `ecosystem/llm/models.py`.
7. Orchestrator calls `ecosystem/llm/client.py`.
8. Orchestrator emits an event through `ecosystem/observability/events.py`.

## Applications
- Use this graph when tracing turn execution order.
- Use this graph when debugging where a request is blocked.
