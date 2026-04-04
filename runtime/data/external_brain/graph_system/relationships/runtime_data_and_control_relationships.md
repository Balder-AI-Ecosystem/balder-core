# Runtime Data And Control Relationships
## Tags: [graph, relationships, data_flow, control_flow, runtime]
## Source: local_repo
## Date: 2026-04-04

## Summary
Relationship graph that combines control edges and data edges across the built runtime system.

## Control Edges
- `main.py` launches `apps/cli.py`
- `apps/cli.py` calls `ecosystem/runtime/orchestrator.py`
- `apps/api.py` calls `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/orchestrator.py` calls `ecosystem/cognition/intent.py`
- `ecosystem/runtime/orchestrator.py` calls `ecosystem/memory/knowledge.py`
- `ecosystem/runtime/orchestrator.py` calls `ecosystem/llm/client.py`
- `ecosystem/runtime/orchestrator.py` emits to `ecosystem/observability/events.py`
- `ecosystem/memory/knowledge.py` delegates to `ecosystem/memory/library.py`
- `ecosystem/execution/runner.py` checks `ecosystem/execution/safety.py`

## Data Edges
- `ecosystem/config/settings.py` reads `config/models.json`
- `ecosystem/config/settings.py` reads `config/runtime.json`
- `ecosystem/config/settings.py` creates runtime directories under `runtime/`
- `ecosystem/memory/library.py` reads `runtime/data/knowledge/`
- `ecosystem/memory/library.py` reads `runtime/data/external_brain/`
- `ecosystem/observability/events.py` writes `runtime/logs/events.jsonl`
- `ecosystem/llm/client.py` reads Ollama endpoint settings
- `ecosystem/llm/client.py` calls Ollama HTTP API

## Applications
- Use this graph when answering "what calls what?"
- Use this graph when answering "what reads or writes this path?"
