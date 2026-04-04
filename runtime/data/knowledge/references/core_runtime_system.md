# Core Runtime System
## Tags: [runtime, architecture, orchestrator, intent, llm, memory, execution]
## Source: local_repo
## Date: 2026-04-04

## Summary
Core runtime path of the local autonomous AI ecosystem. This is the primary reference for how a user request enters the system, how knowledge is retrieved, how the model is called, and where safety and observability sit in the flow.

## Key Concepts
- Entry points are `main.py`, `apps/cli.py`, and `apps/api.py`.
- `ecosystem/runtime/orchestrator.py` is the core coordination layer.
- `ecosystem/cognition/intent.py` decides mode, intent, complexity, and whether knowledge retrieval is needed.
- `ecosystem/memory/knowledge.py` merges local knowledge and external brain retrieval with local-first priority.
- `ecosystem/llm/client.py` is the local model client for Ollama.
- `ecosystem/execution/safety.py` and `ecosystem/execution/runner.py` are the minimal shell execution safety gate and runner.
- `ecosystem/observability/events.py` writes runtime events to `runtime/logs/events.jsonl`.
- `ecosystem/config/settings.py` defines runtime directories, model names, and Ollama timeouts.

## Runtime Flow
1. User enters from `main.py` -> `apps/cli.py` or from HTTP -> `apps/api.py`.
2. Request is sent to `ecosystem/runtime/orchestrator.py`.
3. Orchestrator calls `ecosystem/cognition/intent.py` to classify the turn.
4. If knowledge is needed, `ecosystem/memory/knowledge.py` retrieves from:
   - `runtime/data/knowledge/` first
   - `runtime/data/external_brain/` second
5. Orchestrator builds the system prompt and calls `ecosystem/llm/client.py`.
6. Turn metadata is written through `ecosystem/observability/events.py`.

## Core Rules
- Local knowledge is the primary runtime truth.
- External brain augments missing, broader, or long-term knowledge.
- `graph_system/` is the relationship map for topology, dependencies, and decision lineage.
- Processed knowledge is preferred over raw reference data.
- Safety checks apply before shell execution.

## Critical Files
- `main.py`
- `apps/cli.py`
- `apps/api.py`
- `ecosystem/runtime/orchestrator.py`
- `ecosystem/cognition/intent.py`
- `ecosystem/memory/knowledge.py`
- `ecosystem/memory/library.py`
- `ecosystem/llm/client.py`
- `ecosystem/execution/safety.py`
- `ecosystem/execution/runner.py`
- `ecosystem/observability/events.py`
- `ecosystem/config/settings.py`
