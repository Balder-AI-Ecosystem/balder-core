# System Reality Map

## Purpose

This document answers four practical questions:

1. Where is the live component?
2. What does it read?
3. What does it write?
4. Which runtime lane owns it?

## Runtime lanes

- Entry
  - `main.py`
  - `apps/cli.py`
  - `apps/api.py`
  - `apps/static/dashboard/index.html`
- Core turn lane
  - `ecosystem/runtime/orchestrator.py`
  - `ecosystem/cognition/intent.py`
  - `ecosystem/memory/history.py`
  - `ecosystem/llm/*`
- Knowledge lane
  - `ecosystem/memory/knowledge.py`
  - `ecosystem/memory/router.py`
  - `ecosystem/memory/library.py`
  - `ecosystem/memory/hybrid.py`
  - `ecosystem/memory/grounding.py`
- Autonomy and governance lane
  - `ecosystem/runtime/scheduler.py`
  - `ecosystem/runtime/ops_reporter.py`
  - `ecosystem/self_upgrade/autonomy.py`
  - `ecosystem/self_upgrade/self_audit.py`
  - `ecosystem/self_upgrade/engine.py`
- Research and learning lane
  - `ecosystem/research/pulse.py`
  - `ecosystem/research/world_brain.py`
  - `ecosystem/research/crawlers.py`
- Self-model and memory-write lane
  - `ecosystem/self_model/exporter.py`
  - `ecosystem/memory/lanes.py`
  - `ecosystem/memory/migration.py`
- Observability lane
  - `ecosystem/observability/events.py`
  - `ecosystem/observability/tracing.py`

## Core locator table

| Component | Path | Role | Reads | Writes | Live lane |
| --- | --- | --- | --- | --- | --- |
| CLI launcher | `main.py` | Starts the CLI entrypoint | config, runtime bootstrap | terminal output | entry |
| API surface | `apps/api.py` | Exposes health, traces, autonomy, eval, and knowledge endpoints | HTTP requests, runtime state, reports | HTTP responses | entry |
| Dashboard shell | `apps/static/dashboard/index.html` | Renders the LAB-first operator dashboard and floating chat widget | `/dashboard/api/lab`, `/chat`, `/chat/history` | browser-side state only | entry |
| Turn orchestrator | `ecosystem/runtime/orchestrator.py` | Coordinates user turns and lab handoff | message, history, knowledge, model roles | events, session history, model responses | core |
| Intent router | `ecosystem/cognition/intent.py` | Classifies turn intent and complexity | message, recent context | none | core |
| Chat history | `ecosystem/memory/history.py` | Stores recent conversation history | `runtime/state/session_history.json` | `runtime/state/session_history.json` | core |
| Knowledge base | `ecosystem/memory/knowledge.py` | Local-first retrieval, rerank, and grounding entrypoint | local library, external brain, router budgets | in-memory query plan and grounding contract | knowledge |
| Knowledge router | `ecosystem/memory/router.py` | Chooses primary lane, lane order, and compute budget | `config/external_brain_v2.json`, `config/compute_profiles.json` | route plan in memory | knowledge |
| External brain library | `ecosystem/memory/library.py` | Reads legacy and logical external-brain layouts | `runtime/data/external_brain/` | none | knowledge |
| Hybrid index manager | `ecosystem/memory/hybrid.py` | Builds keyword, semantic, metadata, and graph-aware indices | external-brain documents | `runtime/data/external_brain/index/*`, retrieval benchmark artifacts | knowledge |
| Grounding judge | `ecosystem/memory/grounding.py` | Labels answer confidence mode | retrieved hits and conflict score | grounding contract in memory | knowledge |
| Scheduler | `ecosystem/runtime/scheduler.py` | Heartbeat for autonomy cycles | settings, activity timestamps | scheduler events and state | autonomy |
| Autonomy manager | `ecosystem/self_upgrade/autonomy.py` | Chooses research vs self-upgrade flow | model profile, pulse results, policy state | autonomy state, backlog, reports | autonomy |
| Research pulse | `ecosystem/research/pulse.py` | Triage external signals into research work | source registry, crawler output | queue, source health, rejected signals, reports | research |
| World-brain promotion pipeline | `ecosystem/research/world_brain.py` | Promotes `raw -> filtered -> canonical` world knowledge | filtered research inputs | canonical world artifacts and gap backlog | research |
| Self audit | `ecosystem/self_upgrade/self_audit.py` | Builds inventory, drift, failure, and upgrade evidence | codebase, runtime state, recent events | self-model state artifacts and upgrade candidate files | autonomy |
| Self-brain exporter | `ecosystem/self_model/exporter.py` | Copies verified self-model summaries into the self lane | self-model inventory, route index, state schema | `runtime/data/external_brain/self/*`, export manifest | self-model |
| Procedural and user managers | `ecosystem/memory/lanes.py` | Writes procedural schemas and user-memory artifacts | explicit write requests, legacy skills library | `runtime/data/external_brain/procedural/*`, `runtime/data/external_brain/user/*`, manifests | self-model |
| Migration manager | `ecosystem/memory/migration.py` | Copies legacy external-brain artifacts into logical lanes | legacy external-brain layout | migration manifest and archive manifest | self-model |
| Event sink | `ecosystem/observability/events.py` | Emits structured telemetry | runtime payloads | `runtime/logs/events.jsonl` | observability |
| Ops reporter | `ecosystem/runtime/ops_reporter.py` | Generates daily and weekly runtime reports | runtime state and recent events | `runtime/state/runtime_ops_reports.json`, `runtime/outputs/*.md` | observability |

## Canonical read/write map

- `config/models.json`
  - read by runtime settings and model-role resolution
- `config/runtime.json`
  - read by runtime settings, scheduler, and policy consumers
- `config/external_brain_v2.json`
  - read by external-brain libraries, routing, and hybrid indexing
- `config/compute_profiles.json`
  - read by the knowledge router
- `runtime/state/session_history.json`
  - read and written by `history.py`
- `runtime/state/*.json`
  - written by scheduler, autonomy, self-audit, migration, eval, and reporting flows
- `runtime/logs/events.jsonl`
  - written by `observability/events.py`
  - read by reporting, self-audit, and tests
- `runtime/data/knowledge/*`
  - read by the local knowledge library
- `runtime/data/external_brain/*`
  - read by the external-brain library and hybrid index
  - written by promotion, export, lane, and migration flows
- `runtime/outputs/*.md`
  - written by ops reporter, retrieval benchmark, and autonomy/research flows

## Removed surfaces

There is still no `ecosystem/observability/dashboard.py`, `static/observatory.html`, or legacy `static/index.html` observability page in the live system.

The live UI surfaces are now:

- `/dashboard`
- `/dashboard/api/lab`
- `/chat`
- `/chat/history`

## Audit rule

If a doc or code comment claims a capability, it must point to:

1. the live file that implements it
2. the state, log, or artifact it reads or writes
3. the runtime lane that owns it

If it cannot satisfy all three, treat the claim as stale or aspirational.
