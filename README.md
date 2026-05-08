# He sinh thai AI tu tri

JARVIS la local-first runtime cho chat, action execution, web/office/desktop
automation, self-model va autonomy cycle.

## Diem vao chinh

- CLI: `python -m apps.cli` (hien la stub trong giai doan runtime simplification)
- API: `python -m apps.api`

## Cau truc repo

```text
apps/        entry points
ecosystem/   runtime va domain code
runtime/     state, logs, outputs, local data
config/      json config
docs/        architecture va runbook
scripts/     helper scripts
tests/       grouped test suites by boundary
```

## Kien truc route hien tai

Route da duoc lam sach theo nguyen tac:

- `ecosystem.domains.action_router.reducer.reduce_route` la route authority.
- `ecosystem.domains.action_router.surfaces.route_turn_surface` la shim thu
  signal + build `TurnSurfaceDecision`.
- `RouteEnvelope` la contract canonical cho office/web/lab executors.
- `ecosystem.runtime.orchestrator` chi dispatch theo decision, khong route lai.
- Khong con fallback cheo `office -> web` hoac `web -> office`.
- Neu route can execution ma handler miss, runtime tra
  `route_dispatch_failed`.

Tai lieu lien quan:

- [docs/architecture/ARCHITECTURE.md](/d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/docs/architecture/ARCHITECTURE.md)
- [docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md](/d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md)
- [docs/architecture/JARVIS_ROUTE_ENVELOPE_CONTRACT_20260503.md](/d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/docs/architecture/JARVIS_ROUTE_ENVELOPE_CONTRACT_20260503.md)

## Test layout

Test khong con nam phang o root `tests/`. Chung da duoc gom theo boundary:

- `tests/architecture/`
- `tests/autonomy/`
- `tests/benchmarks/`
- `tests/browser_agent/`
- `tests/connectors/`
- `tests/desktop_control/`
- `tests/governance/`
- `tests/intelligence/`
- `tests/kernel/`
- `tests/memory/`
- `tests/office/`
- `tests/observability/`
- `tests/research/`
- `tests/routing/`
- `tests/runtime/`
- `tests/skills/`
- `tests/system/`

Chi con lai o root `tests/`:

- `tests/conftest.py`
- `tests/README.md`

## Test gates

### 1. Quick gate

Kiem tra structure, collect, import policy:

```powershell
python scripts/run_architecture_gate.py --collect-only
```

### 2. Route gate

Dung khi sua router, route contract, office/web dispatch:

```powershell
python scripts/run_workflow_gate.py
```

Mo rong hon:

```powershell
python scripts/run_workflow_gate.py --full
```

Mac dinh gate nho tap trung vao routing contracts/core + autonomy. `--full` them `tests/routing/runtime/`, `tests/runtime/`, va `tests/governance/`.

Trang thai hien tai:

```text
152 passed
```

### 3. Runtime gate

Dung khi sua API, orchestrator, task lifecycle, lab/runtime ops:

```powershell
python -m pytest tests/runtime -q
```

### 4. Browser/Desktop gate

Dung khi sua browser agent, extension, GUI broker, desktop control:

```powershell
python -m pytest tests/browser_agent tests/desktop_control -q
```

### 5. Office/Connector gate

Dung khi sua Google Workspace, office assistant, office bridge:

```powershell
python -m pytest tests/office tests/connectors -q
```

### 6. Memory/Kernel gate

Dung khi sua RAG, navigation, context, kernel stage/control:

```powershell
python -m pytest tests/memory tests/kernel -q
```

### Surface gate

Dung khi can mot gate gop nho cho office, connectors, browser/desktop, memory, skills:

```powershell
python scripts/run_surface_gate.py
```

Mo rong hon:

```powershell
python scripts/run_surface_gate.py --full
```

Mac dinh gate nho bo qua `tests/connectors/` vi boundary nay hien can migration rieng.

### 7. Heavy gate

Chi chay khi can benchmark/readiness/soak:

```powershell
python -m pytest tests/benchmarks tests/system -q
```

## Working rules

Doc truoc:

- [WORKING_RULES.md](/d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/WORKING_RULES.md)
- [tests/README.md](/d:/Autobot/Local%20Autonomous%20AI%20Ecosystem/tests/README.md)

Nguyen tac quan trong:

- Dung graph/scope resolver truoc khi doc rong.
- Refactor route phai giu `reduce_route()` la route authority.
- Test moi phai dat vao dung folder boundary; khong them lai `test_*.py` o root
  `tests/` neu khong co ly do rat ro.
