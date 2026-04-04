# Orchestrator Core Flow
## Tags: [orchestrator, runtime, core, flow]
## Source: local_repo
## Date: 2026-04-04

## Summary
`ecosystem/runtime/orchestrator.py` is the central runtime coordinator. It selects the model, builds knowledge context, calls the LLM, and emits turn events.

## Key Concepts
- Calls `analyze_intent(...)` first.
- Retrieves context through `KnowledgeBase` when intent requires knowledge.
- Chooses `fast` or `reasoning` model through `get_model_roles()`.
- Builds the system prompt with local-first and graph-system rules.
- Calls `LLMClient.generate(...)` through `asyncio.to_thread(...)`.
- Emits `turn_completed` through `emit_event(...)`.

## Applications
- Use this reference when tracing a full turn from input to output.
- Use this reference when debugging why runtime behavior changed after edits.
