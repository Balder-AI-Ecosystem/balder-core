# Autonomous AI Ecosystem + LAB

Clean repository layout for a local-first autonomous AI system built around:

- Gemma 4 E2B for intent routing and lightweight responses
- Gemma 4 E4B for reasoning, planning, and final synthesis
- A minimal runtime path with fewer filters and fewer legacy layers
- A separate `lab/` area for benchmarks, evals, and experiments

## Repo layout

```text
apps/        CLI and API entrypoints
ecosystem/   Runtime source code
lab/         Benchmarks, evals, datasets, experiments
runtime/     Local state, logs, outputs, knowledge
config/      JSON configuration
docs/        Current architecture and runbook
scripts/     Helper launch scripts
tests/       Minimal smoke tests
```

## Quick start

```powershell
python main.py
```

API:

```powershell
python -m apps.api
```
