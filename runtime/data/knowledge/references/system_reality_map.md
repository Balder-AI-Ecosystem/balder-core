# System Reality Map
## Tags: [system_map, locator, runtime, relationships, dependencies]
## Source: local_repo
## Date: 2026-04-04

## Summary
Practical locator map for the built system. Use this when you need to know where a component lives, what it does, what it reads and writes, and which modules it connects to.

## Core Locations
- `main.py` starts CLI mode.
- `apps/cli.py` owns startup preflight, model warmup, and the interactive loop.
- `apps/api.py` owns HTTP endpoints.
- `ecosystem/runtime/orchestrator.py` is the central turn coordinator.
- `ecosystem/cognition/intent.py` is the intent router.
- `ecosystem/memory/knowledge.py` merges local knowledge and external brain hits.
- `ecosystem/memory/library.py` scaffolds knowledge roots and runs weighted search.
- `ecosystem/llm/client.py` talks to Ollama.
- `ecosystem/llm/models.py` maps model roles.
- `ecosystem/config/settings.py` defines runtime paths and model config.
- `ecosystem/execution/runner.py` and `ecosystem/execution/safety.py` handle shell execution control.
- `ecosystem/observability/events.py` writes turn events.

## Runtime Data Roots
- `runtime/data/knowledge/` -> local working knowledge
- `runtime/data/external_brain/` -> supplementary long-term knowledge
- `runtime/logs/` -> runtime logs and events
- `runtime/state/` -> mutable runtime state
- `runtime/outputs/` -> runtime outputs
- `runtime/tmp/` -> temporary runtime files

## Key Relationships
- CLI and API both call the orchestrator.
- Orchestrator calls intent routing, knowledge retrieval, model generation, and event logging.
- Knowledge retrieval reads local-first then external brain.
- Graph system stores topology, dependency, entity, and relationship maps.

## Applications
- Use this reference when asking "what is where?"
- Use this reference when asking "what reads or writes this?"
- Use this reference when asking "which component depends on which?"
