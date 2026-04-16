# Runbook

## Start surfaces

CLI:

```powershell
python main.py
```

API:

```powershell
python -m apps.api
```

Fixed port stack:

```powershell
.\scripts\start_runtime_stack.ps1 -Port 8001
.\scripts\start_runtime_stack.ps1 -Public -Port 8001
```

Supervisor:

```powershell
.\scripts\run_runtime_service.ps1
```

Bootstrap writable LAB before bringing up the API:

```powershell
python -m ecosystem.runtime.bootstrap --reason manual
```

## Validation and gates

Capability matrix:

```powershell
python scripts/run_capability_matrix.py
```

Short soak:

```powershell
python scripts/run_soak.py --probes 2 --interval 0.5
```

Multi-round soak campaign:

```powershell
python scripts/run_soak_campaign.py --rounds 2 --interval-minutes 0 --probe-count 2 --no-sleep
```

Long-running soak prove-out:

```powershell
python scripts/run_soak_proveout.py
```

## External-brain maintenance

Logical-lane migration:

```powershell
python scripts/migrate_external_brain_v2.py
```

## Startup and recovery helpers

Runtime scheduled task:

```powershell
.\scripts\install_runtime_task.ps1 -Mode Login -RunNow
.\scripts\uninstall_runtime_task.ps1
```

Runtime startup-folder fallback:

```powershell
.\scripts\install_runtime_startup.ps1 -RunNow
.\scripts\uninstall_runtime_startup.ps1
```

Recovery task:

```powershell
.\scripts\install_runtime_recovery_task.ps1 -Mode Login -RunNow
.\scripts\uninstall_runtime_recovery_task.ps1
```

Recovery startup-folder fallback:

```powershell
.\scripts\install_runtime_recovery_startup.ps1 -RunNow
.\scripts\uninstall_runtime_recovery_startup.ps1
```

## Runtime roots

- Logs: `runtime/logs/`
- Outputs: `runtime/outputs/`
- State: `runtime/state/`
- Local knowledge: `runtime/data/knowledge/`
- External brain: `runtime/data/external_brain/`

## Key runtime files

Health and runtime ops:

- `runtime/state/runtime_preflight.json`
- `runtime/state/runtime_watchdog_status.json`
- `runtime/state/runtime_service_status.json`
- `runtime/state/runtime_service_recovery.json`
- `runtime/state/runtime_bootstrap_status.json`
- `runtime/state/runtime_ops_reports.json`
- `runtime/state/lab_runtime.json`

Autonomy and eval gates:

- `runtime/state/autonomy_run_status.json`
- `runtime/state/autonomy_policy_state.json`
- `runtime/state/scheduler_status.json`
- `runtime/state/latest_canary_state.json`
- `runtime/state/latest_capability_matrix.json`
- `runtime/state/latest_autonomy_outcome_grade.json`
- `runtime/state/latest_soak_run.json`
- `runtime/state/latest_soak_campaign.json`
- `runtime/state/latest_soak_proveout.json`
- `runtime/state/autonomy_run_history.jsonl`
- `runtime/state/soak_campaign_history.jsonl`

External-brain and self-model maintenance:

- `runtime/state/external_brain_migration_manifest.json`
- `runtime/state/external_brain_archive_manifest.json`
- `runtime/state/self_brain_export_manifest.json`
- `runtime/state/procedural_brain_manifest.json`
- `runtime/state/latest_retrieval_benchmark.json`

## HTTP endpoints

- `GET /`
- `GET /health`
- `GET /dashboard`
- `GET /dashboard/api/lab`
- `POST /chat`
- `GET /chat/history`
- `GET /traces/live`
- `POST /traces/replay`
- `POST /traces/compare`
- `GET /autonomy/status`
- `POST /autonomy/run`
- `GET /runtime/preflight`
- `GET /runtime/watchdog`
- `GET /runtime/policy`
- `GET /runtime/reports`
- `POST /runtime/reports/run`
- `GET /evals/capability/latest`
- `POST /evals/capability/run`
- `GET /evals/transcript/latest`
- `POST /evals/transcript/run`
- `GET /evals/autonomy-outcome/latest`
- `POST /evals/autonomy-outcome/run`
- `GET /evals/soak/latest`
- `POST /evals/soak/run`
- `GET /evals/soak-proveout/latest`
- `POST /evals/soak-proveout/run`
- `GET /governance/canary`
- `GET /knowledge/status`
- `GET /knowledge/search?query=...`

## Operational rules

- `/dashboard` is a thin UI shell over runtime state and API data.
- `/dashboard/api/lab` is the current LAB-first dashboard data surface.
- `/chat` is a thin wrapper over the runtime turn orchestrator.
- Every autonomy cycle should pass through `runtime preflight`.
- `runtime preflight = blocked` means a core dependency is down.
- `runtime preflight = degraded` means the core runtime can still answer, but writable mutation or an adjacent capability is unavailable.
- `runtime watchdog` is the runtime instability signal.
- `runtime reports` generates daily and weekly markdown summaries in `runtime/outputs/`.
- External-brain migration preserves legacy read compatibility and writes both manifests into `runtime/state/`.
- Startup-folder fallbacks are only for login-based recovery; they do not replace a true headless service.

## Knowledge behavior

- Runtime retrieval is local-first from `runtime/data/knowledge/`.
- `runtime/data/external_brain/` augments local truth with world, self, procedural, and user lanes.
- Hybrid indexing warms `runtime/data/external_brain/index/` and remains optional under degraded compute profiles.
- Raw external material is not allowed to outrank canonical or verified artifacts by default.

## Operator preflight

Before changing runtime behavior, read:

- `docs/modules/orchestrator-kernel/AGENT_WORKING_RULES.md`
- `docs/modules/repo-map/SYSTEM_REALITY_MAP.md`
- `docs/modules/memory-knowledge/SELF_MODEL_ARCHITECTURE_CONTRACT.md`
- `docs/modules/memory-knowledge/EXTERNAL_BRAIN_ARCHITECTURE_CONTRACT.md`
