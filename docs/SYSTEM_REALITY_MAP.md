# System Reality Map

## Muc tieu

Tai lieu nay tra loi 4 cau hoi thuc te:

1. Thanh phan core nam o dau?
2. No lam gi?
3. No doc du lieu tu dau va ghi du lieu vao dau?
4. No lien ket voi thanh phan nao tren runtime critical path?

## Physical layout

- User entrypoints:
  - `main.py`
  - `apps/cli.py`
  - `apps/api.py`
- Runtime core modules:
  - `ecosystem/runtime/orchestrator.py`
  - `ecosystem/cognition/intent.py`
  - `ecosystem/memory/knowledge.py`
  - `ecosystem/memory/library.py`
  - `ecosystem/llm/client.py`
  - `ecosystem/llm/models.py`
  - `ecosystem/config/settings.py`
  - `ecosystem/execution/runner.py`
  - `ecosystem/execution/safety.py`
  - `ecosystem/observability/events.py`
- Mutable runtime data:
  - `runtime/data/knowledge/`
  - `runtime/data/external_brain/`
  - `runtime/logs/`
  - `runtime/outputs/`
  - `runtime/state/`
  - `runtime/tmp/`
- Static config:
  - `config/models.json`
  - `config/runtime.json`
- Human docs:
  - `docs/`

## Core locator table

| Component | Path | Role | Reads | Writes | Upstream | Downstream |
| --- | --- | --- | --- | --- | --- | --- |
| CLI launcher | `main.py` | Starts the CLI mode | none | none | user shell | `apps/cli.py` |
| CLI runtime loop | `apps/cli.py` | Preflight, warmup, interactive turn loop | model health via `LLMClient`, user input | terminal output | `main.py` | `ecosystem/runtime/orchestrator.py` |
| API surface | `apps/api.py` | HTTP endpoints for chat and knowledge | request payloads, `KnowledgeBase` | HTTP responses | HTTP clients | `run_turn`, `KnowledgeBase` |
| Orchestrator | `ecosystem/runtime/orchestrator.py` | Central turn coordinator | user message, intent, knowledge hits, model roles | event payload via `emit_event` | CLI, API | `intent.py`, `knowledge.py`, `client.py`, `events.py` |
| Intent router | `ecosystem/cognition/intent.py` | FAST/DEEP logic, choose model, complexity, retrieval | user message, intent model role | none | orchestrator | `LLMClient.generate`, fallback heuristics |
| Knowledge layer | `ecosystem/memory/knowledge.py` | Self-RAG V2, merge local and external brain | `LocalKnowledgeLibrary`, `ExternalBrainLibrary` | none | orchestrator, API | `library.py`, grounding logic |
| Search/scaffold | `ecosystem/memory/library.py` | Scaffolds roots, indexes docs by token overlap | `runtime/data/knowledge/`, `runtime/data/external_brain/` | creates missing scaffold directories | `knowledge.py` | filesystem roots |
| LLM client | `ecosystem/llm/client.py` | Talks to Ollama and warms models | `settings.py`, Ollama HTTP API | none | orchestrator, intent, CLI preflight | Ollama endpoints |
| Model roles | `ecosystem/llm/models.py` | Maps configured model names into runtime roles | `settings.py` | none | orchestrator, intent, CLI preflight | role selection |
| Runtime settings | `ecosystem/config/settings.py` | Bootstraps paths and runtime config | `.env`, `config/models.json`, `config/runtime.json` | creates runtime directories | most runtime modules | all runtime paths/config values |
| Execution runner | `ecosystem/execution/runner.py` | Runs shell commands after safety check | command string, workdir | subprocess outputs only | execution callers | `safety.py`, subprocess |
| Execution safety | `ecosystem/execution/safety.py` | Blocks destructive patterns | command string | none | `runner.py` | allow/block decision |
| Event sink | `ecosystem/observability/events.py` | Appends runtime events | event payload, `settings.py` | `runtime/logs/events.jsonl` | orchestrator | event log file |

## Runtime read/write map

- `ecosystem/config/settings.py`
  reads `.env`, `config/models.json`, `config/runtime.json`
  writes directory bootstrap under `runtime/`
- `ecosystem/memory/library.py`
  reads `runtime/data/knowledge/`
  reads `runtime/data/external_brain/`
  reads `config/external_brain.json` and optional `config/local_knowledge.json`
  writes scaffold directories when missing
- `ecosystem/runtime/orchestrator.py`
  reads user message and retrieved context
  writes turn event payload through `ecosystem/observability/events.py`
- `ecosystem/observability/events.py`
  writes `runtime/logs/events.jsonl`
- `apps/api.py`
  reads HTTP requests
  writes HTTP responses
- `apps/cli.py`
  reads console input
  writes console output

## High-level control flow

1. User enters from `main.py` -> `apps/cli.py` or directly via `apps/api.py`.
2. Both entrypoints call `ecosystem/runtime/orchestrator.py`.
3. Orchestrator asks `ecosystem/cognition/intent.py` to classify the turn.
4. If needed, orchestrator asks `ecosystem/memory/knowledge.py` for local-first retrieval.
5. `knowledge.py` delegates search to `ecosystem/memory/library.py`.
6. Orchestrator selects a model role through `ecosystem/llm/models.py`.
7. Orchestrator calls `ecosystem/llm/client.py`.
8. Orchestrator emits `turn_completed` through `ecosystem/observability/events.py`.

## High-level data flow

- Core runtime references belong in `runtime/data/knowledge/references/`.
- Practical workflows belong in `runtime/data/knowledge/workflows/`.
- Long-term graph relationships belong in `runtime/data/external_brain/graph_system/`.
- Generalized long-term knowledge belongs in `runtime/data/external_brain/knowledge_base/`.
- Raw source material belongs in `runtime/data/external_brain/raw_data/`.

## Audit rule

Neu mot phan core da duoc xay nhung agent khong the nhanh chong tra loi:
- no nam o file nao
- no doc/ghi gi
- no lien ket voi module nao

thi coverage van chua du va phai seed them vao runtime knowledge hoac graph system.
