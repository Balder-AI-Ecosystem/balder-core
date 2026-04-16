# Architecture

## Current operating model

The live runtime is built around four connected loops:

1. CLI turn loop
   `main.py` -> `apps/cli.py` -> `ecosystem/runtime/orchestrator.py`
2. HTTP operator surface
   `apps/api.py` -> runtime health, traces, evals, autonomy, knowledge endpoints, dashboard shell, and thin chat surface
3. Autonomy loop
   `ecosystem/runtime/scheduler.py` -> `ecosystem/self_upgrade/autonomy.py` -> `ecosystem/self_upgrade/self_audit.py` -> `ecosystem/runtime/ops_reporter.py`
4. Knowledge OS loop
   `ecosystem/memory/knowledge.py` -> `router.py` -> `library.py` -> `hybrid.py` -> `grounding.py`, with write-side flows from `world_brain.py`, `exporter.py`, `lanes.py`, and `migration.py`

## Live runtime paths

```text
CLI or API
  -> ecosystem/runtime/orchestrator.py
  -> ecosystem/cognition/intent.py
  -> ecosystem/memory/history.py
  -> ecosystem/memory/knowledge.py
  -> ecosystem/llm/models.py
  -> ecosystem/llm/client.py
  -> ecosystem/observability/events.py

Knowledge plane
  -> ecosystem/memory/router.py
  -> ecosystem/memory/library.py
  -> ecosystem/memory/hybrid.py
  -> ecosystem/memory/grounding.py

Autonomy and learning plane
  -> ecosystem/runtime/scheduler.py
  -> ecosystem/self_upgrade/autonomy.py
  -> ecosystem/self_upgrade/self_audit.py
  -> ecosystem/runtime/ops_reporter.py
  -> ecosystem/research/pulse.py
  -> ecosystem/research/world_brain.py
  -> ecosystem/self_model/exporter.py
  -> ecosystem/memory/lanes.py
  -> ecosystem/memory/migration.py
```

## Active subsystems

- Entry and orchestration
  - `main.py`
  - `apps/cli.py`
  - `apps/api.py`
  - `ecosystem/runtime/orchestrator.py`
  - `ecosystem/runtime/scheduler.py`
- Cognition and model access
  - `ecosystem/cognition/intent.py`
  - `ecosystem/llm/client.py`
  - `ecosystem/llm/models.py`
- Local knowledge and external brain
  - `ecosystem/memory/knowledge.py`
  - `ecosystem/memory/router.py`
  - `ecosystem/memory/library.py`
  - `ecosystem/memory/hybrid.py`
  - `ecosystem/memory/grounding.py`
  - `ecosystem/memory/lanes.py`
  - `ecosystem/memory/migration.py`
- Research and promotion
  - `ecosystem/research/pulse.py`
  - `ecosystem/research/world_brain.py`
  - `ecosystem/research/crawlers.py`
- Self model and upgrade governance
  - `ecosystem/self_upgrade/autonomy.py`
  - `ecosystem/self_upgrade/self_audit.py`
  - `ecosystem/self_upgrade/engine.py`
  - `ecosystem/self_model/*`
- Observability and reporting
  - `ecosystem/observability/events.py`
  - `ecosystem/observability/tracing.py`
  - `ecosystem/runtime/ops_reporter.py`

## Canonical sources of truth

- Source code
  - `apps/`
  - `ecosystem/`
  - `scripts/`
- Runtime policy
  - `config/models.json`
  - `config/runtime.json`
  - `config/external_brain_v2.json`
  - `config/compute_profiles.json`
- Mutable runtime evidence
  - `runtime/state/*.json`
  - `runtime/logs/events.jsonl`
- Retrieval roots
  - `runtime/data/knowledge/`
  - `runtime/data/external_brain/`
- Human-facing summaries
  - `runtime/outputs/*.md`
  - `docs/*.md`

## UI surfaces

The repo now exposes:

- a minimal dashboard shell at `/dashboard`
- a LAB data surface at `/dashboard/api/lab`
- a thin HTTP chat surface at `/chat`

The dashboard is a consumer of runtime state, traces, events, and reports. It must stay thin and should not become a second orchestration layer.

## Design rules

1. A file is only part of the architecture if it is on a live import or execution path.
2. Runtime claims must resolve to code, config, state, logs, or eval artifacts.
3. Local knowledge remains the project-specific operational truth; external brain augments it.
4. Canonical self-brain artifacts may describe the system, but live values stay in `runtime/state/`.
