# Repo Layout

```text
apps/
  api.py
  cli.py

ecosystem/
  cognition/
  config/
  execution/
  llm/
  memory/
  observability/
  runtime/

lab/
  benchmarks/
  datasets/
  evals/
  experiments/
  reports/

runtime/
  data/knowledge/
  data/external_brain/
  logs/
  outputs/
  state/
  tmp/

config/
  models.json
  runtime.json

docs/
  ARCHITECTURE.md
  CORE_COMPONENT_COVERAGE.md
  EXTERNAL_BRAIN_PRODUCT_MAPPING.md
  REPO_LAYOUT.md
  RUNBOOK.md
  SYSTEM_REALITY_MAP.md
```

## Separation rules

- Runtime source belongs in `ecosystem/`.
- Experimentation belongs in `lab/`.
- Mutable local state belongs in `runtime/`.
- Current documentation belongs in `docs/`.
