# Autonomous AI Ecosystem

Local-first autonomous runtime with:

- CLI and FastAPI operator surfaces
- Lane-based external-brain retrieval and grounding
- Research pulse, world-brain promotion, and self-audit loops
- Runtime traces, evals, and ops reporting

The live repo no longer exposes a dashboard or web chat UI. The supported entrypoints are the CLI and the API in `apps/api.py`.

## Repo layout

```text
apps/        CLI and FastAPI entrypoints
ecosystem/   Runtime source code
lab/         Benchmarks, evals, datasets, experiments
runtime/     Local state, logs, outputs, knowledge
config/      JSON configuration
docs/        Canonical human-facing documentation
scripts/     Launch, migration, and validation helpers
tests/       Regression coverage
```

## Start

CLI:

```powershell
python main.py
```

API:

```powershell
python -m apps.api
```

## Canonical docs

- `docs/README.md`
- `docs/ARCHITECTURE.md`
- `docs/SYSTEM_REALITY_MAP.md`
- `docs/RUNBOOK.md`
- `docs/OBSERVABILITY_STANDARD.md`
- `docs/SELF_MODEL_ARCHITECTURE_CONTRACT.md`
- `docs/EXTERNAL_BRAIN_ARCHITECTURE_CONTRACT.md`
- `docs/EXTERNAL_BRAIN_REFACTOR_PLAN.md`
- `docs/AGENT_WORKING_RULES.md`

## Runtime truth hierarchy

1. Filesystem source code under `apps/`, `ecosystem/`, and `scripts/`
2. `runtime/state/*.json` and `runtime/logs/events.jsonl`
3. `config/*.json`
4. `runtime/data/knowledge/` and `runtime/data/external_brain/`
5. `docs/`
