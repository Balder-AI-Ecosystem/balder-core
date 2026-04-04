# Architecture

## Design goals

- Keep the runtime path short and modular.
- Use Gemma 4 E2B for intent routing and "FAST" execution.
- Use Gemma 4 E4B for "DEEP" reasoning, planning, and tool synthesis.
- J3.5 Strategy: Dynamic pipeline selection based on task complexity.
- MetaClaw Integration: Enable idle-sensing for continuous cognitive evolution.
- Keep `lab/` separate from production runtime code.

## Runtime path

```text
apps/cli.py or apps/api.py
  -> ecosystem/runtime/orchestrator.py
  -> ecosystem/cognition/intent.py (FAST/DEEP router)
  -> ecosystem/memory/knowledge.py (Self-RAG V2)
  -> ecosystem/llm/client.py (Gemma 4 / Qwen 2.5)
```

## Critical runtime components

- Core coordinator: `ecosystem/runtime/orchestrator.py`
- Intent router: `ecosystem/cognition/intent.py`
- Knowledge merge layer: `ecosystem/memory/knowledge.py`
- Search and scaffold layer: `ecosystem/memory/library.py`
- Model client: `ecosystem/llm/client.py`
- Model role mapping: `ecosystem/llm/models.py`
- Runtime settings: `ecosystem/config/settings.py`
- Execution gate: `ecosystem/execution/safety.py`
- Execution runner: `ecosystem/execution/runner.py`
- Observability sink: `ecosystem/observability/events.py`

See [Core Component Coverage](d:/Autobot/Local Autonomous AI Ecosystem/docs/CORE_COMPONENT_COVERAGE.md) for audit coverage across source, runtime knowledge, and graph system.
See [System Reality Map](d:/Autobot/Local Autonomous AI Ecosystem/docs/SYSTEM_REALITY_MAP.md) for practical locator, read/write paths, and dependency view.

## Execution policy

The runtime keeps only a minimal safety gate for destructive shell commands.
It does not run a multi-layer judge stack.

## Knowledge policy

Local retrieval reads from `runtime/data/knowledge/` first.
`runtime/data/external_brain/` is a supplementary layer for missing or specialized knowledge and long-term memory.
The runtime does not delete local knowledge to use the external brain.
