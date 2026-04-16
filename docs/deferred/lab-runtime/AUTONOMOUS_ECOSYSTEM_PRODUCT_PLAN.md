# Autonomous Ecosystem Product Plan

## Thu Tu Nen Lam Tiep

Thu tu chot:

1. Workflow engine
2. DOM/CDP lane
3. Coc Coc extension
4. Connector cho Drive/Gmail
5. Workflow memory + benchmarks

## Tien Do Hien Tai Theo Thu Tu Chot

| Thu tu | Hang muc | Trang thai | Danh gia ngan |
| --- | --- | --- | --- |
| 1 | Workflow engine | in_progress | Nen tang da co kha nhieu: lifecycle, task queue, idempotency, rollback manifest, product readiness, API/status surface. Moi nhat workflow da duoc auto-wire vao `AutonomyRunController` + `AutonomousEvolutionManager` theo callback step start/complete/fail. Van chua xong phan long-run reliability va workflow soak proof de coi la closed. |
| 2 | DOM/CDP lane | in_progress | Da co `browser_debug.py` voi lane CDP that: open URL, observe page, click text, fill field, snapshot DOM/visible text. Browser workflow benchmark hien tai da cover extension/session round-trip, session handoff continuity, va reconnect recovery khi command da dispatch nhung extension session bi dut quang. Van chua closed vi transport CDP/extension chua du product-grade cho web workflow dai hon, multi-tab, va browser restart phuc tap hon. |
| 3 | Coc Coc extension | in_progress | Da co extension `browser_extension/coccoc_jarvis_bridge` + runtime bridge + tests round-trip. Bridge hien tai co stale-command protection, session continuity theo `browser_name/window_id/tab_id`, health/history snapshot, va immediate inflight recovery khi session reconnect. Van chua phai extension product-grade day du vi chua co process-level watchdog sau browser crash/restart that va chua co long-run soak cho tab churn cao. |
| 4 | Connector cho Drive/Gmail | in_progress | Da co `GoogleWorkspaceConnectorManager`, state/API inspect-refresh, dynamic tool contract cho `google_drive`/`gmail`, read-only runtime adapter that, va OAuth bootstrap local de xin quyen/exchange code thanh token file. Van chua xong onboarding UX day du, multi-account handling, va cac write workflow/product flow. |
| 5 | Workflow memory + benchmarks | in_progress | Memory lane da mo rong ro: grounding/history/hybrid/lanes/navigation/router. Benchmark lane cung da co nhieu runner va artifact. Nhung governance + workflow-memory contract + benchmark cover cho cac lane moi van chua khop thanh 1 goi closed. |

## Ket Luan Ngan

Neu hoi "lam tiep cai gi ngay bay gio", thu tu hop ly van la:

1. Dong workflow engine den muc chay workflow on dinh va co soak/recovery proof that.
2. Day DOM/CDP lane len benchmark that cho browser workflow, khong dung o muc helper primitives.
3. Chot Coc Coc extension tu V1 bridge thanh lane on dinh cho browser session that.
4. Sau khi browser lane on, moi mo connector Drive/Gmail.
5. Cuoi cung dong workflow memory + benchmark cover cho toan bo lane tren.

## Checklist Executable

- [~] Workflow engine
- [~] DOM/CDP lane
- [~] Coc Coc extension
- [~] Connector cho Drive/Gmail
- [~] Workflow memory + benchmarks

Quy uoc:

- `[ ]` chua bat dau
- `[~]` dang lam / da co nen tang nhung chua closed
- `[x]` da xong

## Modularization Documents

Bo 3 tai lieu chuan cho huong module-first cua repo:

- `docs/modules/orchestrator-kernel/JARVIS_EXECUTION_MANDATE.md`
- `docs/modules/repo-map/JARVIS_ARCHITECTURE_AUDIT.md`
- `docs/modules/orchestrator-kernel/ORCHESTRATOR_KERNEL_ARCHITECTURE.md`
- `docs/modules/repo-map/MODULE_REFACTOR_ROADMAP.md`

Vai tro:

- `JARVIS_EXECUTION_MANDATE.md`: mandate mac dinh de JARVIS tu chay plan ma chi dung lai khi gap escalation that
- `JARVIS_ARCHITECTURE_AUDIT.md`: map hien trang repo va coupling that
- `ORCHESTRATOR_KERNEL_ARCHITECTURE.md`: contract dich cho nao dieu phoi
- `MODULE_REFACTOR_ROADMAP.md`: thu tu refactor de chi can "cam them" module moi

## Cap Nhat Neural Computer Charter Probe 2026-04-12

Trong luc cho JARVIS doc `docs/deferred/neural-computer/neural_computer_local_project_v1.md` de chi phan tich van ban va tra loi bang text, runtime chat da lo ra mot loi side-effect route can uu tien fix:

- probe 1 bi route nham sang `desktop_action` va mo `https://docs.google.com`;
- probe 2 van route nham sang `desktop_action` va mo `C:\\Users\\Admin\\Desktop`;
- ca 2 probe deu bo qua explicit instruction `khong duoc goi tool/browser/desktop`.

Ket luan fix/nang cap:

1. `P0 - control/router safety`
   - them `analysis_only` / `no_tool` gate that;
   - uu tien chan action lane khi prompt ro rang chi yeu cau doc/phan tich/report;
   - them regression tests cho prompt text-only.
2. `P1 - LAB experiment discipline`
   - Neural Computer experiment phai di theo `stepwise ladder`, khong duoc nhay thang vao integrated run;
   - sau moi step phai co report va reviewer gate.
3. `P1 - evaluation artifact discipline`
   - luu `turn evaluation log` rieng cho cac probe doc charter, de bien loi route va chat quality thanh data nang cap repo.

## Cap Nhat Kernel Contract Freeze 2026-04-12

Da bat dau phase 1 trong `MODULE_REFACTOR_ROADMAP.md` theo huong it breakage nhat: dong bang shared contract truoc khi tach file/lane lon.

Thay doi chinh:

- them package contract moi:
  - `ecosystem/contracts/__init__.py`
  - `ecosystem/contracts/kernel.py`
- package moi nay chot shared schema cho:
  - `TaskRequest`
  - `TaskResult`
  - `CapabilityDescriptor`
  - `ModuleManifest`
  - `ExecutionContext`
  - `HealthSnapshot`
  - shared risk/failure/status taxonomy
- `ToolAdapterContract` gio co conversion sang `CapabilityDescriptor` va `ModuleManifest`
- `ToolAdapterRegistry.write()` gio persist them:
  - `module_count`
  - `capability_count`
  - `manifests`
- `ToolActionManager` gio ghi kem `task_request` va `task_result` chuan hoa vao payload execution, nhung van giu nguyen shape cu de khong vo API/test lane hien co
- them test moi:
  - `tests/test_kernel_contracts.py`
  - mo rong `tests/test_tool_adapter_registry.py`
  - mo rong `tests/test_software_tools.py`

Verification da chay:

```powershell
python -m pytest tests\test_kernel_contracts.py tests\test_tool_adapter_registry.py tests\test_software_tools.py -q -p no:cacheprovider
```

Ket qua: `37 passed`, `1 warning`.

```powershell
python -m pytest tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `68 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `393 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_tool_adapter_registry.py
```

Ket qua: `pass`, `contract_count=10`, `module_count=10`, `capability_count=28`.

Y nghia hien tai:

- phase 1 contract freeze da co code that trong repo, khong con la doc-only target;
- registry da co module manifest inventory de sau nay module moi co the duoc attach vao kernel bang registration ro rang hon;
- execution lane da bat dau tra ve `TaskRequest/TaskResult` chuan hoa, tao nen mat phang de kernel route/lifecycle ve sau khong can tiep tuc phu thuoc vao payload rieng tung lane.

## Cap Nhat Module Manifest Registry Routing 2026-04-12

Da day them mot buoc nua sau contract freeze: manifest khong chi duoc persist ra registry file ma da bat dau tham gia vao runtime routing.

Thay doi chinh:

- them `ecosystem/registry/module_registry.py`
- `ModuleManifestRegistry` ho tro:
  - load manifest tu `ToolAdapterRegistry`
  - resolve `capability -> module_manifest + capability_descriptor`
  - resolve tu `TaskRequest`
  - snapshot module/capability inventory
- `ToolActionManager` gio co `module_registry` rieng va gate capability theo registry:
  - request di vao runtime se duoc map thanh `TaskRequest`
  - capability nao khong dang ky trong manifest se bi chan som voi `tool_unavailable`
- them test moi:
  - `tests/test_module_manifest_registry.py`
  - mo rong `tests/test_software_tools.py` cho case capability khong dang ky

Verification da chay:

```powershell
python -m pytest tests\test_module_manifest_registry.py tests\test_tool_adapter_registry.py tests\test_software_tools.py tests\test_kernel_contracts.py -q -p no:cacheprovider
```

Ket qua: `41 passed`, `1 warning`.

```powershell
python -m pytest tests\test_runtime_api.py tests\test_software_interaction_benchmark.py -q -p no:cacheprovider
```

Ket qua: `70 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `397 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_tool_adapter_registry.py
```

Ket qua: `pass`, `contract_count=10`, `module_count=10`, `capability_count=28`.

Y nghia hien tai:

- kernel da co registry layer dau tien de route theo capability contract thay vi chi dua vao `adapter_name`;
- manifest da bat dau duoc dung nhu inventory/validation surface that, dung huong voi `ORCHESTRATOR_KERNEL_ARCHITECTURE.md`;
- buoc tiep theo hop ly la dung registry + contract nay de tach dan request normalization/routing ra khoi `ecosystem/runtime/orchestrator.py`.

## Cap Nhat Orchestrator Kernel Helper Extraction 2026-04-12

Da bat dau phase 2 trong `MODULE_REFACTOR_ROADMAP.md`: lam mong `ecosystem/runtime/orchestrator.py` theo huong kernel coordination thay vi om helper lane-specific.

Thay doi chinh:

- them `ecosystem/runtime/kernel_router.py`
  - chuyen cac helper normalize/control/desktop routing ra module rieng:
    - turn-note va short-reply normalization
    - experiment/critical control decision
    - desktop action request/response shaping
- them `ecosystem/runtime/navigation_router.py`
  - chuyen cac helper navigation/browser lane ra module rieng:
    - navigation memory response
    - read/fetch/browser-session request builders
    - workflow step parsing
    - navigation read execution helper
    - fetch/browser-session/interact response shaping
    - analysis prompt builders
- `ecosystem/runtime/orchestrator.py` hien tai chi import va phoi hop cac helper nay, thay vi giu implementation noi bo trong cung file

Verification da chay:

```powershell
python -m pytest tests\test_orchestrator_prompt.py tests\test_navigation_memory.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `119 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest tests\test_software_interaction_benchmark.py tests\test_software_tools.py -q -p no:cacheprovider
```

Ket qua: `35 passed`, `1 warning`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `397 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_software_interaction_benchmark.py
```

Ket qua: `pass`, `15/15` case, artifact o `runtime/outputs/software_interaction_benchmark_20260411T210931Z.md`.

Y nghia hien tai:

- `orchestrator.py` da bat dau giong kernel that hon: helper routing/control va navigation execution shaping da co ownership rieng;
- benchmark va prompt regression cho chat/browser/navigation van pass, nen refactor nay dang o muc structure-only, khong doi behavior;
- buoc tiep theo hop ly la rut tiep cac early-return branch lon trong `_run_turn_traced()` thanh handler rieng cho:
  - navigation memory save
  - navigation workflow
  - navigation interaction/read
  - desktop auto-action

## Cap Nhat Orchestrator Branch Handler Extraction 2026-04-12

Da day phase 2 them 1 buoc: khong chi tach helper, ma da tach cac short-circuit branch that sang handler module rieng.

Thay doi chinh:

- them `ecosystem/runtime/turn_handlers.py`
  - gom `navigation memory save`, `navigation workflow`, `navigation interaction`, `navigation read`
  - dong goi chung metadata/result/event cho cac turn short-circuit
  - tach `desktop auto-action response`, `direct self-model response`, `control gate response` thanh helper rieng
  - tach them `lab execution branch` va `general answer branch` thanh coordination handlers
  - tach them `assistant_meta/result/turn_completed` thanh finalizer chung cho kernel turn
- `ecosystem/runtime/orchestrator.py`
  - goi `try_handle_navigation_turn(...)` som trong `_run_turn_traced()`
  - khong con giu inline branch logic cho navigation early-return
  - desktop/self/gate/lab/general-answer branch duoc phoi hop qua handler thay vi inline block
  - phan cuoi `history.save + result build + turn_completed emit` da duoc delegate cho finalizer

Verification da chay:

```powershell
python -m pytest tests\test_orchestrator_prompt.py tests\test_navigation_memory.py tests\test_runtime_api.py tests\test_software_tools.py tests\test_software_interaction_benchmark.py -q -p no:cacheprovider
```

Ket qua: `154 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `397 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- `orchestrator.py` da bot vai tro lane executor; branch-level ownership da co dia chi rieng thay vi chi la helper function;
- phase 2 da chuyen ro tu `helper extraction` sang `handler extraction`, dung huong voi `kernel-first`;
- `assistant_meta/result finalization` va `turn_completed emission` da bat dau co finalizer rieng, nen `_run_turn_traced()` hien tai da gan hon vai tro coordinator that;
- buoc tiep theo hop ly la rut phan `trace/update metadata` va `reasoning escalation scoring` thanh kernel coordination primitive, sau do moi xem tiep co nen tach `intent/control analysis` thanh stage runner rieng hay khong.

## Cap Nhat Kernel Coordination Primitive Extraction 2026-04-12

Da tach them lop coordination primitive cho telemetry kernel.

Thay doi chinh:

- them `ecosystem/runtime/kernel_coordination.py`
  - gom `publish_reasoning_coordination(...)`
  - chiu trach nhiem `update_trace_metadata(...)` va emit `reasoning_escalation_scored`
  - van nhan `trace_updater` va `event_emitter` inject tu orchestrator de giu nguyen test surface/observability contract
- `ecosystem/runtime/orchestrator.py`
  - khong con inline block trace metadata + reasoning escalation event payload
  - goi coordination primitive rieng sau deep-reasoning stage
- them test moi `tests/test_kernel_coordination.py`
  - khoa contract `trace updater + event emitter` o muc don vi

Verification da chay:

```powershell
python -m pytest tests\test_kernel_coordination.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `110 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `398 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- kernel da co them 1 lop primitive tach biet giua `branch handlers` va `observability coordination`;
- `_run_turn_traced()` da bot them mot cum payload-building noi tuyen, tiep tuc dung huong `kernel-first`;
- buoc tiep theo hop ly la xem xet tach `intent/control analysis + deep reasoning kickoff` thanh stage runner rieng neu muon lam mong them orchestrator.

## Cap Nhat Kernel Stage Runner Extraction 2026-04-12

Da tach them lop stage runner cho pha `analysis -> control -> deep reasoning kickoff`.

Thay doi chinh:

- them `ecosystem/runtime/kernel_stage_runner.py`
  - gom `run_analysis_and_reasoning_stage(...)`
  - xu ly:
    - forced experiment routing
    - self-query override routing
    - `analyze_intent(...)`
    - control normalization
    - desktop auto-routing
    - reasoning escalation scoring
    - retrieval/generation query shaping
    - self-understanding context + graph context decision
    - deep reasoning kickoff
- `ecosystem/runtime/orchestrator.py`
  - khong con inline cum logic tren
  - nhan lai `stage_result` va tiep tuc qua coordination/fan-in path
- them test moi `tests/test_kernel_stage_runner.py`
  - khoa contract cua stage bundle o muc don vi

Verification da chay:

```powershell
python -m pytest tests\test_kernel_stage_runner.py tests\test_kernel_coordination.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `111 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `399 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- kernel hien da co day du hon 3 lop:
  - `stage runner`
  - `coordination primitive`
  - `branch/finalization handlers`
- `_run_turn_traced()` da bot ro logic orchestration noi tuyen, tien gan hon vai `stage order + route shell`;
- buoc tiep theo hop ly la xem co nen tach tiep `self-model routing prelude` va `history/turn-note prelude` thanh preflight stage rieng hay dung lai vi ROI bat dau giam.

## Cap Nhat Kernel Prelude Extraction 2026-04-12

Da tach them preflight layer cho phan dau chat turn.

Thay doi chinh:

- them `ecosystem/runtime/kernel_prelude.py`
  - `prepare_turn_preflight(...)`
    - `history.list_recent`
    - build `turn_note`
    - prior/recent context merge
    - save user turn vao history
  - `run_self_model_prelude(...)`
    - self-model route qua `SelfQueryRouter`
    - emit progress event cho self-model lane
    - build `direct_self_response`
- `ecosystem/runtime/orchestrator.py`
  - phan dau `_run_turn_traced()` da goi prelude primitives thay vi inline logic
- them test moi:
  - `tests/test_kernel_prelude.py`

Verification da chay:

```powershell
python -m pytest tests\test_kernel_prelude.py tests\test_kernel_stage_runner.py tests\test_kernel_coordination.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `113 passed`, `3 warnings`, `7 subtests passed`.

## Cap Nhat Execution-Lab Module Boundary 2026-04-12

Da day phase 3 them mot buoc ro rang hon: execution lane hien tai da co module boundary rieng thay vi de kernel va navigation lane goi truc tiep `ToolActionManager`.

Thay doi chinh:

- them `ecosystem/execution/module.py`
  - `ExecutionLabModule`
  - expose:
    - `execute_tool_action(...)`
    - `execute_tool_action_async(...)`
    - `run_lab_goal(...)`
    - `module_manifest()`
    - `health_snapshot()`
- `ecosystem/runtime/orchestrator.py`
  - khoi tao `ExecutionLabModule` mot lan cho moi turn
  - truyen cung execution surface nay vao:
    - `try_handle_navigation_turn(...)`
    - `run_analysis_and_reasoning_stage(...)`
    - `handle_lab_execution_branch(...)`
- `ecosystem/runtime/turn_handlers.py`
  - navigation workflow/read/interaction va LAB branch da di qua `execution_module`
  - kernel khong con shaping navigation execution bang `ToolActionManager` local nua
- them test moi:
  - `tests/test_execution_module.py`
  - cap nhat `tests/test_kernel_stage_runner.py` theo contract `execution_module`

Verification da chay:

```powershell
python -m pytest tests\test_execution_module.py tests\test_kernel_prelude.py tests\test_kernel_stage_runner.py tests\test_kernel_coordination.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py tests\test_software_tools.py tests\test_software_interaction_benchmark.py -q -p no:cacheprovider
```

Ket qua: `151 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `404 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- phase 3 da co surface that de kernel goi execution-lab theo interface on dinh hon;
- `ExecutionLabModule` da co manifest + health snapshot rieng, dung huong `module-first` va `plugin-ready`;
- buoc ROI tot tiep theo la phase 4: tach `browser-automation` khoi `execution-lab` de browser/session/watchdog tro thanh execution submodule doc lap.

## Cap Nhat Browser Automation Module Boundary 2026-04-12

Da bat dau phase 4 theo cach it rui ro nhat: tach browser lane read-only surface va health ownership ra khoi `ToolActionManager` truoc, trong khi giu nguyen execution behavior hien tai.

Thay doi chinh:

- them `ecosystem/execution/browser_module.py`
  - `BrowserAutomationModule`
  - expose:
    - `extension_snapshot()`
    - `debug_snapshot()`
    - `gui_broker_snapshot()`
    - `runtime_snapshot()`
    - `module_manifest()`
    - `health_snapshot()`
- mo public `snapshot()` cho `ecosystem/execution/browser_debug.py`
  - browser debug lane hien tai co owner read-only ro rang nhu extension va gui broker
- `apps/api.py`
  - them singleton `browser_automation_module`
  - route snapshot/read-only browser health da di qua module nay:
    - `GET /tools/gui-broker`
    - `GET /tools/browser-extension`
    - `GET /tools/browser-automation`
    - `GET /browser-extension/status`
  - `_runtime_debug_payload()` da gom them `browser_automation` va `browser_debug`
- them test moi:
  - `tests/test_browser_automation_module.py`
  - mo rong `tests/test_runtime_api.py` cho route `/tools/browser-automation`

Verification da chay:

```powershell
python -m pytest tests\test_browser_automation_module.py tests\test_browser_debug.py tests\test_runtime_api.py tests\test_browser_extension.py tests\test_software_tools.py tests\test_software_interaction_benchmark.py -q -p no:cacheprovider
```

Ket qua: `120 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `408 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- browser lane da co aggregate module surface rieng cho health/snapshot thay vi troi vao execution manager chung;
- phase 4 da co boundary that hon o control-plane va API layer;
- buoc tiep theo neu tiep tuc phase 4 la dua browser execution ownership (khong chi snapshot) vao module nay, sau do moi sang phase 5 `memory-knowledge`.

## Cap Nhat Browser Execution Ownership 2026-04-12

Da day them mot nhip nua trong phase 4: `BrowserAutomationModule` khong chi dung cho health/read-only API nua, ma da tro thanh owner chung cua browser execution dependencies duoc `ToolActionManager` va runtime API dung lai.

Thay doi chinh:

- `ecosystem/execution/software_tools.py`
  - `ToolActionManager` nhan `browser_automation_module` optional
  - mac dinh manager se tao va giu `BrowserAutomationModule` rieng
  - `web_browser`, `browser_session`, `gui` adapters hien tai da dung chung:
    - `extension_bridge`
    - `debug_bridge`
    - `gui_broker_client`
    tu module nay
  - `gui_broker_snapshot()`, `browser_extension_snapshot()`, `browser_debug_snapshot()` da delegate ve browser module
- `apps/api.py`
  - `tool_action_manager` gio duoc khoi tao bang singleton `browser_automation_module`
  - browser extension session/command endpoints da goi truc tiep qua `browser_automation_module.extension_bridge`
  - `_gui_window_probe()` cung uu tien browser module snapshot thay vi manager-local snapshot
- them test:
  - `tests/test_software_tools.py`
    - khoa viec `ToolActionManager` re-use browser module injected
  - `tests/test_runtime_api.py`
    - browser extension endpoints patch qua `browser_automation_module.extension_bridge`

Verification da chay:

```powershell
python -m pytest tests\test_software_tools.py tests\test_runtime_api.py tests\test_browser_automation_module.py tests\test_browser_extension.py tests\test_software_interaction_benchmark.py -q -p no:cacheprovider
```

Ket qua: `117 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `409 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- browser lane da co owner dependency that hon, khong con moi noi tu tao `extension/debug/gui broker` rieng;
- benchmark/browser workflow va API session bridge van giu nguyen behavior;
- buoc ROI tiep theo la phase 5 `memory-knowledge`, trừ khi muon day phase 4 them mot nhip nua de tach browser-specific execution shaping khoi `software_tools.py`.

## Cap Nhat Memory Knowledge Module Boundary 2026-04-12

Da bat dau phase 5 theo huong it breakage: kernel van giu behavior cu, nhung history/knowledge/navigation bootstrap da duoc gom vao module memory rieng.

Thay doi chinh:

- them `ecosystem/memory/module.py`
  - `MemoryKnowledgeModule`
  - expose:
    - `history(session_id)`
    - `knowledge_base()`
    - `navigation_memory()`
    - `module_manifest()`
    - `health_snapshot()`
- `ecosystem/memory/__init__.py`
  - export `MemoryKnowledgeModule`
- `ecosystem/runtime/orchestrator.py`
  - `_run_turn_traced()` gio tao:
    - `history`
    - `kb`
    - `navigation_memory`
    qua `MemoryKnowledgeModule`
  - van inject `_get_history`, `KnowledgeBase`, `NavigationMemory` vao module de giu compatibility voi test surface hien tai
- them test moi:
  - `tests/test_memory_knowledge_module.py`

Verification da chay:

```powershell
python -m pytest tests\test_memory_knowledge_module.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py tests\test_navigation_memory.py tests\test_knowledge_base.py -q -p no:cacheprovider
```

Ket qua: `125 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `412 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- phase 5 da co memory boundary thuc su o muc bootstrap va module contract;
- kernel da bat dau phu thuoc vao memory module thay vi tao truc tiep cac object memory chinh;
- buoc tiep theo hop ly la dua retrieval/grounding operations vao `MemoryKnowledgeModule`, roi moi tinh tiep ownership rule cho memory writes.

## Cap Nhat Memory Read Path Ownership 2026-04-12

Da day them mot nhip nua trong phase 5: memory module khong chi lo bootstrap object nua, ma da bat dau own ca read/write path dang duoc kernel dung that.

Thay doi chinh:

- `ecosystem/memory/module.py`
  - them wrappers:
    - `list_recent_turns(...)`
    - `recent_context(...)`
    - `save_history_message(...)`
    - `build_knowledge_context(...)`
    - `search_knowledge(...)`
    - `recover_knowledge(...)`
    - `assess_grounding(...)`
    - `primary_lane(...)`
    - `knowledge_conflict_score(...)`
- `ecosystem/runtime/kernel_prelude.py`
  - `prepare_turn_preflight(...)` da co the di qua `memory_module` cho:
    - history list
    - recent context read
    - user turn write
- `ecosystem/runtime/turn_handlers.py`
  - desktop/self/control responses, lab execution branch, general answer branch, finalizer va short-circuit finalizer da delegate retrieval/grounding/history save qua `memory_module`
- `ecosystem/runtime/orchestrator.py`
  - active `_run_turn_traced()` da truyen `memory_module` xuyen suot preflight, navigation turn, answer branches va finalizer
- them test:
  - `tests/test_kernel_prelude.py`
    - them case cho `prepare_turn_preflight(..., memory_module=...)`
  - `tests/test_memory_knowledge_module.py`
    - them case khoa `recover_knowledge(...)`

Verification da chay:

```powershell
python -m pytest tests\test_memory_knowledge_module.py tests\test_kernel_prelude.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py tests\test_navigation_memory.py tests\test_knowledge_base.py -q -p no:cacheprovider
```

Ket qua: `129 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `414 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- active kernel path da giam them coupling voi `ChatHistory` va `KnowledgeBase` internals;
- phase 5 da tien tu muc `object bootstrap` sang muc `operation surface`;
- buoc tiep theo hop ly nhat la dua navigation memory operations va ownership rule vao `MemoryKnowledgeModule`, roi sau do moi mo phase 6 `connectors`.

## Cap Nhat Navigation Memory Delegation 2026-04-12

Da gom them phan navigation memory operations vao `MemoryKnowledgeModule`, de phase 5 gan nhu da dat muc `operation surface` day du cho lane memory.

Thay doi chinh:

- `ecosystem/memory/module.py`
  - them wrappers cho navigation lane:
    - `parse_navigation_save_request(...)`
    - `upsert_navigation_destination(...)`
    - `parse_navigation_read_request(...)`
    - `parse_navigation_interaction_request(...)`
    - `parse_navigation_workflow_clauses(...)`
    - `resolve_navigation_open_target(...)`
- `ecosystem/runtime/turn_handlers.py`
  - `try_handle_navigation_turn(...)` da route save/read/interaction/workflow parsing qua `memory_module`
  - `_handle_navigation_save_turn(...)` da upsert destination qua `memory_module`
- `ecosystem/runtime/navigation_router.py`
  - `_parse_navigation_workflow_steps(...)` gio nhan parser inject de workflow clause/read/interaction parsing co the di qua `MemoryKnowledgeModule`
- them test:
  - `tests/test_memory_knowledge_module.py`
    - khoa navigation wrapper delegation

Verification da chay:

```powershell
python -m pytest tests\test_memory_knowledge_module.py tests\test_navigation_memory.py tests\test_orchestrator_prompt.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `125 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `415 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- active memory lane da co module owner cho bootstrap, retrieval, grounding, history IO va navigation delegation;
- phase 5 hien tai da kha gan muc hoan tat o active kernel path;
- buoc tiep theo hop ly nhat la mo phase 6: `connectors` thanh module pluggable dung nghia.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `401 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- `_run_turn_traced()` hien da duoc tach thanh cac lop ro hon:
  - `prelude`
  - `stage runner`
  - `coordination primitive`
  - `branch handlers`
  - `finalizer`
- phan con lai trong orchestrator da nghiêng ro ve `stage ordering + dependency wiring`, khong con om nhieu lane logic inline nhu truoc;
- ROI cua viec tach tiep bat dau giam. Neu di tiep, huong hop ly nhat la chi tach khi co boundary that su co y nghia, vi du `navigation gate pre-check` thanh gate primitive, thay vi tiep tuc cat nho co hoc.

## Cap Nhat Workflow Engine 2026-04-11

Da them foundation cho workflow engine theo huong runtime-first, khong tao mot lane tach roi khoi task/lifecycle hien co:

- them `ecosystem/runtime/workflow_engine.py`
- workflow co `workflow_id`, `steps`, `depends_on`, `current_step_id`, history va active queue state
- moi workflow step duoc gan vao `AutonomyTaskQueue` thay vi dung state rieng
- ho tro cac lane step:
  - create workflow
  - start step
  - transition step
  - complete step
  - fail step
- dependency gate:
  - step co dependency chua xong thi khong duoc start
  - step sau tu dong mo sang `ready` khi dependency `completed`
- API moi:
  - `GET /autonomy/workflows`
  - `GET /autonomy/workflows/{workflow_id}`
  - `POST /autonomy/workflows`
  - `POST /autonomy/workflows/{workflow_id}/steps/start`
  - `POST /autonomy/workflows/{workflow_id}/steps/{step_id}/transition`
  - `POST /autonomy/workflows/{workflow_id}/steps/{step_id}/complete`
  - `POST /autonomy/workflows/{workflow_id}/steps/{step_id}/fail`

Verification da chay:

```powershell
python -m pytest tests\test_workflow_engine.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `67 passed`, `3 warnings`, `7 subtests passed`.

## Cap Nhat Workflow Engine Va Browser Workflow Benchmark 2026-04-11

Da day tiep 2 huong quan trong trong thu tu chot:

- workflow engine khong con dung o muc state/API:
  - `AutonomyRunController` tu tao workflow cho moi autonomy run;
  - `AutonomousEvolutionManager.run_cycle()` phat callback theo cac step:
    - `runtime_compute`
    - `research_intake`
    - `self_audit`
    - `upgrade_or_research`
    - `finalize_state`
  - controller dong bo workflow state `start -> executing -> complete/fail` vao `AutonomyWorkflowEngine`;
  - autonomy run status hien tai co:
    - `workflow_id`
    - `workflow_status`
    - `workflow_current_step_id`
- DOM/browser lane da co benchmark workflow that thay vi chi unit primitive:
  - `SoftwareInteractionBenchmarkRunner` co them cac case:
    - `browser_session_observe_extension`
    - `browser_session_click_text_extension`
    - `browser_session_fill_field_extension`
  - benchmark nay di qua `ToolActionManager` + `browser_session` + `BrowserExtensionBridge` command queue round-trip, khong dung mock unit test don le.

Verification da chay:

```powershell
python -m pytest tests\test_workflow_engine.py tests\test_autonomy_lifecycle.py tests\test_autonomy_manager.py tests\test_runtime_ops.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `90 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest tests\test_software_tools.py tests\test_software_interaction_benchmark.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `91 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_software_interaction_benchmark.py
```

Ket qua: `pass`, `13/13` case.

Case moi nhat da pass:

- `browser_session_observe_extension`
- `browser_session_click_text_extension`
- `browser_session_fill_field_extension`

Artifact:

- `runtime/outputs/software_interaction_benchmark_20260411T161411Z.md`
- `runtime/state/latest_software_interaction_benchmark.json`

Full regression sau khi canh lai benchmark expectation desktop action:

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `366 passed`, `3 warnings`, `7 subtests passed`.

## Cap Nhat Coc Coc Extension Reliability Va Google Workspace Connector Foundation 2026-04-11

Da day tiep 2 hang muc tiep theo trong thu tu chot:

- Coc Coc / browser extension bridge:
  - `BrowserExtensionBridge` hien tai co command lifecycle an toan hon:
    - khong redeliver command dang `dispatched` neu van con fresh;
    - stale dispatched command tu dong quay lai `pending`;
    - command qua han tu dong `failed` voi `failure_category=timeout`;
    - snapshot co them:
      - `pending_commands`
      - `inflight_commands`
      - `failed_commands`
      - `session_age_seconds`
  - dieu nay giam ro nguy co queue bi ket do tab/session treo hoac command mat ack.
- Connector Drive/Gmail:
  - them `ecosystem/connectors/google_workspace.py`;
  - them `GoogleWorkspaceConnectorManager`;
  - ghi state `latest_google_workspace_connectors.json`;
  - API moi:
    - `GET /connectors/google-workspace`
    - `POST /connectors/google-workspace/refresh`
  - connector foundation hien tai detect local path:
    - `runtime/state/connectors/google_workspace/client_secret.json`
    - `runtime/state/connectors/google_workspace/drive_token.json`
    - `runtime/state/connectors/google_workspace/gmail_token.json`

Verification:

```powershell
python -m pytest tests\test_browser_extension.py tests\test_google_workspace_connectors.py tests\test_runtime_api.py tests\test_software_tools.py tests\test_software_interaction_benchmark.py -q -p no:cacheprovider
```

Ket qua: `102 passed`, `3 warnings`, `7 subtests passed`.

State connector that da duoc refresh:

```powershell
@'
from ecosystem.connectors import GoogleWorkspaceConnectorManager
print(GoogleWorkspaceConnectorManager().refresh())
'@ | python -
```

Ket qua hien tai:

- `overall_status=missing`
- `google_drive=disabled`
- `gmail=disabled`

Artifact:

- `runtime/state/latest_google_workspace_connectors.json`

Full regression sau increment nay:

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `374 passed`, `3 warnings`, `7 subtests passed`.

## Cap Nhat Coc Coc Session Handoff Continuity 2026-04-12

Da day tiep workstream `DOM/CDP lane + Coc Coc extension` theo huong reliability that hon cho browser workflow:

- `BrowserExtensionBridge.next_command()` hien tai nhan them browser context:
  - `browser_name`
  - `tab_id`
  - `window_id`
- command queue luu `session_key` theo browser/tab/window context, nen khi tab reload hoac extension tao `session_id` moi thi command van co the duoc redispatch dung session neu context browser van la cung tab/window;
- API `GET /browser-extension/commands/next` da pass-through browser context do de extension co the poll command theo browser state that;
- software interaction benchmark da co them case:
  - `browser_session_click_text_extension_session_handoff`
- case moi nay verify flow:
  - command duoc enqueue tren session cu;
  - extension poll bang session moi;
  - bridge van dispatch dung command;
  - workflow click hoan tat tren session moi ma khong fail vi mismatch `session_id`.

Verification da chay:

```powershell
python -m pytest tests\test_browser_extension.py tests\test_runtime_api.py tests\test_software_interaction_benchmark.py tests\test_software_tools.py -q -p no:cacheprovider
```

Ket qua gom:

- `77 passed`, `3 warnings`, `7 subtests passed`
- `31 passed`, `1 warning`

```powershell
python lab\benchmarks\run_software_interaction_benchmark.py
python -m pytest -q -p no:cacheprovider
```

Ket qua:

- software interaction benchmark: `pass`, `14/14` case
- full regression: `388 passed`, `3 warnings`, `7 subtests passed`

Artifact moi nhat:

- `runtime/outputs/software_interaction_benchmark_20260411T181549Z.md`
- `runtime/state/latest_software_interaction_benchmark.json`

## Cap Nhat Coc Coc Reconnect Recovery Watchdog 2026-04-12

Da day tiep workstream `DOM/CDP lane + Coc Coc extension` theo huong restart/reconnect recovery:

- `BrowserExtensionBridge` hien tai co health state rieng:
  - `session_updates`
  - `disconnect_count`
  - `reconnect_count`
  - `handoff_count`
  - `recovered_commands`
  - `last_session_event`
  - `last_disconnect_at`
  - `last_reconnect_at`
  - `recent_sessions`
- snapshot browser extension gio khong chi bao `available/stale`, ma con cho thay history va watchdog signal de runtime co the nhin ra session churn;
- khi session moi reconnect lai cung browser context (`browser_name/window_id/tab_id`), command dang `dispatched` se duoc requeue ngay ve `pending`, khong can cho timeout retry window moi tiep tuc workflow;
- software interaction benchmark da co them case:
  - `browser_session_click_text_extension_reconnect_recovery`
- benchmark case moi nay verify flow:
  - command da tung bi dispatch;
  - session cu bi stale/disconnected;
  - session moi reconnect lai;
  - command duoc recover va complete tren session moi.

Verification da chay:

```powershell
python -m pytest tests\test_browser_extension.py tests\test_runtime_api.py tests\test_software_interaction_benchmark.py tests\test_software_tools.py -q -p no:cacheprovider
```

Ket qua gom:

- `79 passed`, `3 warnings`, `7 subtests passed`
- `99 passed`, `3 warnings`, `7 subtests passed`

```powershell
python lab\benchmarks\run_software_interaction_benchmark.py
python -m pytest -q -p no:cacheprovider
```

Ket qua:

- software interaction benchmark: `pass`, `15/15` case
- full regression: `390 passed`, `3 warnings`, `7 subtests passed`

Artifact moi nhat:

- `runtime/outputs/software_interaction_benchmark_20260411T184108Z.md`
- `runtime/state/latest_software_interaction_benchmark.json`

## Cap Nhat Google Workspace Runtime Adapter Va Dynamic Tool Registry 2026-04-12

Da day hang muc Connector Drive/Gmail tu muc foundation len runtime adapter dung duoc trong tool lane:

- `ToolAdapterRegistry` hien tai build them contract dong cho:
  - `google_drive`
  - `gmail`
- contract se tu refresh theo state connector local, nen khi credential/token xuat hien thi lane co the bat len ma khong can restart runtime;
- `ToolActionManager` da co adapter that cho:
  - `google_drive.list_files`
  - `google_drive.get_file`
  - `gmail.list_labels`
  - `gmail.list_messages`
  - `gmail.get_message`
- ca 2 lane hien tai deu la `read_only`, co preview/dry-run, va classify loi auth/service/timeouts theo tool contract;
- `GoogleWorkspaceConnectorManager` da ho tro:
  - doc token/client secret tu state local;
  - refresh access token bang `refresh_token` khi token het han;
  - goi Google Drive/Gmail read API bang bearer token;
  - ghi lai token moi vao state file sau refresh thanh cong.

Verification da chay:

```powershell
python -m pytest tests\test_google_workspace_connectors.py tests\test_tool_adapter_registry.py tests\test_software_tools.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `103 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_tool_adapter_registry.py
```

Ket qua:

- `overall_status=pass`
- `contract_count=10`
- `enabled_count=7`

Artifact:

- `runtime/state/latest_tool_adapter_registry.json`

Full regression sau increment nay:

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `381 passed`, `3 warnings`, `7 subtests passed`.

Trang thai connector that tren may local hien tai van la `disabled` do chua co:

- `runtime/state/connectors/google_workspace/client_secret.json`
- `runtime/state/connectors/google_workspace/drive_token.json`
- `runtime/state/connectors/google_workspace/gmail_token.json`

Nen phan "adapter/runtime lane" da co, nhung phan "credential bootstrap + real local onboarding" van con la viec tiep theo de dong hang muc nay.

## Cap Nhat Google Workspace OAuth Bootstrap 2026-04-12

Da day tiep hang muc Connector Drive/Gmail tu muc "doc token san co" len muc "co local auth bootstrap" de operator co duong cap quyen ro rang:

- `GoogleWorkspaceConnectorManager` hien tai ho tro:
  - tao authorization URL cho tung connector;
  - sinh `state` + PKCE `code_verifier/code_challenge`;
  - luu pending OAuth session vao `connectors/google_workspace/oauth_sessions.json`;
  - exchange authorization code thanh token file local;
  - giu lai `refresh_token`, ghi `expiry`, va refresh snapshot sau khi auth xong.
- API moi:
  - `POST /connectors/google-workspace/{connector_name}/oauth/start`
  - `POST /connectors/google-workspace/{connector_name}/oauth/exchange`
- phan nay chua mo write/send action; van chi mo duong onboard credential cho read-only Drive/Gmail lane da co san.

Verification da chay:

```powershell
python -m pytest tests\test_google_workspace_connectors.py tests\test_runtime_api.py tests\test_software_tools.py tests\test_tool_adapter_registry.py -q -p no:cacheprovider
```

Ket qua gom:

- `74 passed`, `3 warnings`, `7 subtests passed`
- `34 passed`, `1 warning`

```powershell
python lab\benchmarks\run_tool_adapter_registry.py
python -m pytest -q -p no:cacheprovider
```

Ket qua:

- registry benchmark: `pass`, `contract_count=10`, `enabled_count=7`
- full regression: `386 passed`, `3 warnings`, `7 subtests passed`

Trang thai local that van la `disabled` cho `google_drive` va `gmail` neu chua co credential/token file. Nghia la code path da san sang, nhung muon bat len that thi van phai onboard Google app local.

Ngay lap tuc khong coi suc model la blocker chinh. Model co the thay bang API hoac model lon hon. Ke hoach nay tap trung vao he thong, luong agent, gate an toan, lifecycle, observability, va kha nang tu tri dai han.

## Muc Tieu Product

JARVIS duoc xem la product-ready khi co the chay nhu mot autonomous ecosystem noi bo trong thoi gian dai, voi kha nang:

- nhan muc tieu va bien thanh task co lifecycle ro rang;
- lap ke hoach, thuc thi trong sandbox, verify artifact, va ghi lai bang chung;
- tu phan loai loi va retry/backoff dung muc;
- khong promote thay doi neu gate khong xanh;
- co recovery khi service/controller restart;
- co bao cao van hanh hang ngay/hang tuan;
- co audit trail de dieu tra moi quyet dinh;
- co integration tool theo contract, khong goi tool tuy tien;
- co soak proof du thoi gian truoc khi bat che do unattended cao hon.

## Trang Thai Hien Tai

Da co:

- model role separation: intent, planner/reasoner, coder, critic, judge, research, memory, eval;
- runtime preflight;
- scheduler/watchdog;
- autonomy run controller;
- safe self-upgrade pipeline;
- promotion gate va canary state;
- LAB sandbox inspector;
- tracing/events;
- runtime ops report;
- soak/prove-out foundation;
- benchmark harness cho JARVIS-specific va Terminal-Bench;
- regression hien tai: `242 passed`, `3 warnings`, `7 subtests passed`.

Chua du:

- task lifecycle contract chuan hoa tu queue -> plan -> execute -> verify -> close;
- hard verification gate truoc khi coi task la product-done;
- failure taxonomy dung chung cho autonomy, benchmark, tools, service;
- idempotency key va replay policy cho task tu tri;
- rollback manifest cho moi task co side effect;
- long-run soak proof 24-72h voi metrics on dinh;
- tool adapter registry co capability contract, timeout, risk class, va observability;
- product-grade audit UI/API cho run/task/artifact;
- escalation policy khi confidence thap hoac tool thieu;
- memory governance day du: TTL, source, confidence, conflict, redaction;
- autonomy budget guard: thoi gian, command count, token/cost, retry limit;
- release gate rieng cho unattended autonomy mode.

## Product Architecture Target

### 1. Autonomy Task Lifecycle

Moi task tu tri phai co record gom:

- `task_id`, `run_id`, `goal`, `owner_agent`;
- `status`: queued, planning, executing, verifying, completed, failed, blocked, rolled_back;
- `idempotency_key`;
- `risk_class`: read_only, local_write, sandbox_write, external_side_effect;
- `allowed_paths` va `denied_paths`;
- `input_artifacts`, `output_artifacts`;
- `verification_checks`;
- `failure_category`;
- `rollback_plan`;
- `trace_id`, event ids, timestamps.

Acceptance gate:

- khong task nao duoc mark completed neu khong co verification summary;
- task co side effect phai co rollback tier hoac ly do khong rollback duoc;
- repeated command/retry duoc gioi han va ghi metric.

### 2. Failure Taxonomy

Dung chung cac nhom:

- `preflight_blocked`;
- `policy_deferred`;
- `tool_unavailable`;
- `sandbox_unavailable`;
- `model_runtime`;
- `command_parse`;
- `timeout`;
- `dependency_missing`;
- `permission_denied`;
- `verification_failed`;
- `safety_denied`;
- `external_service`;
- `unknown_exception`.

Acceptance gate:

- moi failed/blocked/interrupted run phai co `failure_category`;
- report phai aggregate failure theo category;
- retry/backoff dua tren category, khong dua vao text message tuy tien.

### 3. Verification Gate

Verification phai kiem:

- expected artifact ton tai;
- test/command verify pass;
- no unsafe path write;
- no policy deny bi ignore;
- no unbounded loop;
- state/report duoc ghi dung schema;
- neu la integration external thi co dry-run hoac confirmation gate.

Acceptance gate:

- promotion gate chi chap nhan lifecycle verification `pass`;
- watchdog degrade neu latest lifecycle `fail` hoac `degraded` lap lai.

### 4. Idempotency Va Replay

Moi task can:

- idempotency key sinh tu goal + target + run mode;
- replay policy: skip, resume, replace, or require human;
- last successful artifact pointer;
- duplicate detection.

Acceptance gate:

- scheduler khong trigger cung mot task trong cooldown neu key trung;
- replay khong tao artifact trung lap khong kiem soat.

### 5. Rollback Boundary

Moi task co side effect can:

- snapshot path hoac state-only rollback;
- changed paths manifest;
- rollback tier: none, state_only, repo_snapshot, workspace;
- rollback trigger condition.

Acceptance gate:

- self-upgrade khong promote neu rollback tier thieu;
- external side effect mac dinh bi chan neu chua co adapter confirmation.

### 6. Long-Run Soak

Can cac muc:

- 1h local soak: scheduler/watchdog/report khong crash;
- 4h prove-out: da co foundation;
- 24h unattended beta: queue nho, no external side effect;
- 72h release candidate: co recovery, daily/weekly report, no stuck run.

Metric:

- crash count;
- stuck/interrupted count;
- average run duration;
- cooldown/backoff count;
- failure category distribution;
- memory growth;
- queue depth;
- tool timeout rate;
- verification pass rate.

### 7. Tool Adapter Contract

Moi adapter tool can:

- name/version/capabilities;
- auth status;
- risk class;
- dry-run support;
- timeout;
- retry policy;
- input/output schema;
- trace events;
- failure category mapping.

Zalo, Web, GUI, email/calendar chi mo khi co contract nay.

### 8. Memory Governance

Moi memory item can:

- source;
- confidence;
- created_at/updated_at;
- TTL hoac retention class;
- privacy class;
- conflict set;
- last validated at.

Acceptance gate:

- factual answer khong co source/confidence thi phai abstain hoac ghi UNKNOWN;
- memory conflict khong duoc silently override.

### 9. Product API/UI

Can API/view cho:

- run status;
- task lifecycle timeline;
- failure category chart;
- verification artifact;
- promotion/canary state;
- watchdog health;
- operations report;
- manual pause/resume/abort.

### 10. Release Gates

Mode:

- `dev`: manual, local only;
- `beta`: scheduled, no external side effect;
- `rc`: scheduled + selected adapters, confirmation required;
- `prod`: approved adapters, rollback/soak proof required.

Promotion criteria cho product:

- full regression pass;
- JARVIS-specific benchmark pass;
- Terminal-Bench sample trend stable hoac documented limitation;
- soak prove-out pass;
- latest lifecycle verification pass;
- no active canary failure;
- no blocked preflight;
- product docs/runbook current.

## Implementation Phases

### Phase A - Lifecycle Foundation

- Them module lifecycle/failure taxonomy.
- Ghi `latest_autonomy_lifecycle.json`.
- Append `autonomy_lifecycle_history.jsonl`.
- Them verification summary cho autonomy run.
- Promotion gate doc lifecycle state neu co.

### Phase B - Product Gate

- Them product readiness evaluator.
- Gate gom regression artifact, lifecycle, soak, canary, preflight, benchmark status.
- Xuat `latest_product_readiness.json` va report `.md`.

### Phase C - Task Queue Contract

- Them autonomy task queue schema.
- Them idempotency key va duplicate detection.
- Them retry/backoff per failure category.
- Them CLI/script de enqueue va inspect task.

### Phase D - Rollback Manifest

- Moi task side effect ghi changed paths va rollback tier.
- Self-upgrade report include rollback manifest.
- Promotion gate yeu cau rollback tier phu hop risk.

### Phase E - Long-Run Soak

- Chay 1h, 4h, 24h, 72h theo muc.
- Watchdog aggregate lifecycle va failure taxonomy.
- Report resource/retry/stuck/failure distribution.

### Phase F - Tool Registry

- Dinh nghia adapter contract.
- Port cac integration vao registry.
- Zalo/Web/GUI chi bat sau dry-run va confirmation gate.

### Phase G - Product Surface

- API endpoints cho lifecycle/readiness.
- UI/status page neu can.
- Runbook product operations.

## Work Bat Dau Ngay Trong Repo

Phase hien tai thuc hien ngay:

- tao lifecycle/failure taxonomy;
- ghi latest lifecycle record cho autonomy controller;
- them lifecycle gate vao promotion gate neu record ton tai;
- them unit tests;
- tao product plan nay;
- chay targeted va full regression.

## Cap Nhat Thuc Hien 2026-04-11 01:33 ICT

Da thuc hien:

- Them `ecosystem/runtime/autonomy_lifecycle.py`:
  - `AutonomyLifecycleRecord`;
  - `VerificationCheck`;
  - failure taxonomy mapper;
  - ghi `latest_autonomy_lifecycle.json`;
  - append `autonomy_lifecycle_history.jsonl`.
- Tich hop lifecycle vao `AutonomyRunController`:
  - status run co `lifecycle_stage`;
  - `verification_status`;
  - `failure_category`;
  - `lifecycle_record_path`.
- Tich hop lifecycle vao `PromotionGate`:
  - neu `latest_autonomy_lifecycle.json` ton tai va verification khong `pass`, promotion bi defer;
  - neu record chua ton tai thi cho phep backward-compatible o gate cu.
- Tich hop lifecycle vao watchdog/ops report:
  - `RuntimeWatchdog` doc latest lifecycle va degrade neu status `fail` hoac `unknown`;
  - daily/weekly ops report hien thi `Autonomy lifecycle`.
- Them `ecosystem/runtime/task_lifecycle.py`:
  - autonomy task queue;
  - idempotency key;
  - duplicate active task skip;
  - status transition;
  - complete bat buoc co verification checks;
  - fail tu classify failure category;
  - append-only task history.
- Them `ecosystem/evals/product_readiness.py` va `lab/benchmarks/run_product_readiness.py`:
  - product readiness gate cho `dev`, `beta`, `rc`, `prod`;
  - doc runtime preflight, watchdog, capability matrix, transcript gate, autonomy outcome, soak, soak prove-out, lifecycle, promotion, canary;
  - xuat `latest_product_readiness.json` va report `.md`.
- Them tests:
  - `tests/test_autonomy_lifecycle.py`;
  - `tests/test_task_lifecycle.py`;
  - `tests/test_product_readiness.py`;
  - mo rong `tests/test_promotion_watchdog.py`.

Ket qua verification:

```powershell
python -m pytest tests\test_task_lifecycle.py tests\test_autonomy_lifecycle.py tests\test_product_readiness.py tests\test_runtime_ops.py tests\test_promotion_watchdog.py -q -p no:cacheprovider
```

Ket qua: `37 passed`, `1 warning`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `254 passed`, `3 warnings`, `7 subtests passed`.

Product readiness hien tai:

```powershell
python lab\benchmarks\run_product_readiness.py --target-mode prod
```

Ket qua: `blocked`.

Blocker hien tai:

- `autonomy_lifecycle`: `missing`, vi chua co autonomy run moi sau khi them lifecycle writer;
- `promotion_decision`: `defer`, vi transcript gate hien tai `degraded`;
- transcript gate la warning rieng nhung dang lam promotion gate defer.

Artifact:

- `runtime/state/latest_product_readiness.json`;
- `runtime/outputs/product_readiness_20260410T183334Z.md`.

Next phase nen lam:

- chay mot autonomy cycle nho trong maintenance/manual mode de sinh lifecycle record that;
- fix transcript gate degraded;
- them CLI/API inspect task queue va lifecycle;
- them rollback manifest vao self-upgrade changed paths;
- bat dau 1h soak voi product readiness gate sau moi campaign.

## Cap Nhat Tiep 2026-04-11 01:51 ICT

Da xu ly blocker product gate tu lan truoc:

- `latest_autonomy_lifecycle.json` da duoc sinh tu autonomy run that `20260410T184011Z`;
  - run co `final_mode=research`;
  - `autonomy_state_path` ton tai;
  - `research_pulse_report_path` ton tai;
  - lifecycle verification: `pass`.
- Transcript gate da duoc refresh bang 4 chat traces moi sau khi model runtime hoi phuc:
  - `python scripts\run_transcript_gate.py --max-traces 4`;
  - ket qua: `4/4`, `pass`.
- Promotion decision da duoc refresh:
  - verdict: `ready`;
  - rollback required: `false`;
  - canary: `idle`.
- Product readiness gate hien tai:
  - `python lab\benchmarks\run_product_readiness.py --target-mode prod`;
  - ket qua: `pass`;
  - artifact: `runtime/outputs/product_readiness_20260410T185116Z.md`;
  - state: `runtime/state/latest_product_readiness.json`.

Da them product API/status surface toi thieu:

- `GET /autonomy/lifecycle`;
- `GET /autonomy/tasks`;
- `GET /evals/product-readiness/latest`;
- `POST /evals/product-readiness/run`;
- dashboard lab payload co `autonomy_lifecycle` va `product_readiness`.

Verification sau update API:

```powershell
python -m pytest tests\test_runtime_api.py tests\test_product_readiness.py tests\test_task_lifecycle.py tests\test_autonomy_lifecycle.py -q -p no:cacheprovider
```

Ket qua: `45 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `258 passed`, `3 warnings`, `7 subtests passed`.

Ghi chu ve dinh nghia `prod pass` hien tai:

- Day la product-readiness gate cap he thong cho repo hien tai, khong co nghia la da du 24-72h unattended proof.
- Dieu kien con thieu cho product thuc su van la soak dai han, rollback manifest cho side-effect task, va tool adapter contract cho cac integration ben ngoai.

## Cap Nhat Rollback Manifest 2026-04-11 01:56 ICT

Da them rollback manifest vao safe self-upgrade promotion flow:

- `PromotionResult` co them:
  - `rollback_tier`;
  - `rollback_manifest_path`.
- Khi promotion thanh cong:
  - backup duoc giu lai de audit;
  - manifest ghi path, backup path, before/current sha256, changed/restored flags;
  - rollback tier: `repo_snapshot`.
- Khi promotion fail hoac exception:
  - file duoc restore tu backup;
  - manifest ghi `rollback_triggered=true`;
  - report self-upgrade co section `Rollback Manifest`.

Verification:

```powershell
python -m pytest tests\test_safe_self_upgrade.py tests\test_upgrade_foundation.py tests\test_promotion_watchdog.py -q -p no:cacheprovider
```

Ket qua: `22 passed`, `1 warning`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `259 passed`, `3 warnings`, `7 subtests passed`.

Product gate sau update:

```powershell
python lab\benchmarks\run_product_readiness.py --target-mode prod
```

Ket qua: `pass`.

Artifact moi nhat: `runtime/outputs/product_readiness_20260410T185652Z.md`.

Next phase:

- tool adapter registry contract;
- lifecycle/task queue API write operations neu can enqueue tu UI/API;
- 1h soak proof thuc te voi product-readiness gate chay sau campaign;
- sau do moi mo integration ngoai nhu Zalo/Web/GUI.

## Cap Nhat Tool Adapter Registry 2026-04-11 02:05 ICT

Da them tool adapter registry contract de product-readiness khong chi nhin gate he thong, ma con biet ro tool nao duoc phep chay:

- `ToolAdapterContract`;
- `ToolAdapterRegistry`;
- state file: `runtime/state/latest_tool_adapter_registry.json`;
- CLI: `python lab\benchmarks\run_tool_adapter_registry.py`;
- API:
  - `GET /tools/registry`;
  - `POST /tools/registry/default`.

Default registry hien co:

- enabled/available:
  - `local_files`;
  - `lab_sandbox`;
  - `terminal_bench`;
  - `product_readiness`.
- disabled/planned:
  - `zalo`;
  - `web_browser`;
  - `gui`.

Luot risk:

- external adapter dang `disabled`;
- adapter ngoai bat buoc co `dry_run_supported=true` va `confirmation_required=true` neu sau nay enable;
- adapter enabled nhung unavailable, duplicate, external write thieu confirmation/dry-run, timeout sai se lam registry `blocked`;
- thieu schema/capability se degrade thay vi pass.

Product-readiness gate da duoc nang len:

- them gate `tool_adapter_registry`;
- target `prod` va `rc` coi registry missing la blocker;
- gate hien tai `pass`.

Verification:

```powershell
python lab\benchmarks\run_tool_adapter_registry.py
```

Ket qua: `pass`, `contract_count=7`, `enabled_count=4`, `issues=[]`.

```powershell
python -m pytest tests\test_tool_adapter_registry.py tests\test_product_readiness.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `41 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_product_readiness.py --target-mode prod
```

Ket qua: `pass`.

Artifact moi nhat: `runtime/outputs/product_readiness_20260410T190511Z.md`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `263 passed`, `3 warnings`, `7 subtests passed`.

Next phase:

- them API write operations cho task queue de UI/API co the enqueue, transition, complete, fail task mot cach co audit;
- sau do chay soak proof dai hon, toi thieu 1h truoc khi coi la co bang chung unattended run;
- Zalo/Web/GUI van giu planned/disabled cho den khi co adapter that, dry-run, auth, confirmation gate, va test rieng.

## Cap Nhat Task Queue API Write Operations 2026-04-11 02:13 ICT

Da them API write operations cho autonomy task queue:

- `POST /autonomy/tasks`;
- `POST /autonomy/tasks/{task_id}/transition`;
- `POST /autonomy/tasks/{task_id}/complete`;
- `POST /autonomy/tasks/{task_id}/fail`.

Behavior:

- enqueue van co idempotency key va replay policy;
- transition chi chap nhan status hop le: `queued`, `planning`, `executing`, `verifying`, `blocked`, `rolled_back`, `replaced`;
- `completed` va `failed` khong duoc set bang transition vi phai di qua endpoint rieng de ghi verification/failure metadata;
- complete bat buoc co `verification_checks`;
- fail ghi `failure_category` bang failure classifier hien co;
- missing task tra `404`, payload loi hop le tra `400`.

Verification:

```powershell
python -m pytest tests\test_task_lifecycle.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `49 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_product_readiness.py --target-mode prod
```

Ket qua: `pass`.

Artifact moi nhat: `runtime/outputs/product_readiness_20260410T191309Z.md`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `271 passed`, `3 warnings`, `7 subtests passed`.

Next phase:

- chay soak proof dai hon co artifact that;
- neu soak runner hien tai chua du dai, cap nhat proveout gate de yeu cau freshness/duration ro hon;
- sau soak moi xem lai product-readiness target `prod`.

## Cap Nhat Soak Prove-Out Va Recovery Gate 2026-04-11 02:33 ICT

Da xu ly 2 diem yeu nghiem trong de product gate trung thuc hon:

1. Soak prove-out khong con duoc pass dua tren history roi rac.
2. Recovery controller khong con danh dau `running -> interrupted` qua som khi process moi vua khoi dong.

Thay doi chinh:

- them `soak_proveout_max_gap_hours` vao runtime settings/config;
- `SoakProveOutRunner` co them:
  - `max_gap_hours`;
  - `max_observed_gap_hours`;
  - `gap_ok`;
  - reason rieng khi history co gap lon hon nguong;
- API `POST /evals/soak-proveout/run` nhan them `max_gap_hours`;
- `AutonomyRunController.recover_if_needed()` chi mark stale neu heartbeat/start time vuot `autonomy_stuck_minutes`;
- product-readiness `prod`/`rc` da siet:
  - `transcript_gate=degraded` -> blocker;
  - `soak_proveout=degraded` -> blocker;
  - soak prove-out schema cu thieu `gap_ok/max_gap_hours/max_observed_gap_hours` -> blocker `schema_stale`.

State repair da thuc hien:

- refresh `latest_autonomy_lifecycle.json` tu `autonomy_run_status.json` completed moi nhat de xoa false blocker do race cu;
- tao 4 chat traces moi va rerun transcript gate;
- rerun soak prove-out bang code moi.

Artifact/state hien tai:

- transcript gate: `pass` (`runtime/outputs/transcript_grade_20260410T193339Z.md`);
- soak prove-out: `degraded` vi `max_observed_gap_hours=76.244` > `max_gap_hours=2.0`
  - artifact: `runtime/outputs/soak_proveout_20260410T193146Z.md`;
- product-readiness `prod`: `blocked`
  - blocker: `soak_proveout`;
  - artifact: `runtime/outputs/product_readiness_20260410T193344Z.md`.

Verification:

```powershell
python -m pytest tests\test_product_readiness.py tests\test_soak_proveout.py tests\test_runtime_ops.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `66 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python scripts\run_soak_proveout.py
```

Ket qua: `degraded`, ly do `gap larger than the allowed prove-out gap`.

```powershell
python scripts\run_transcript_gate.py --max-traces 4
```

Ket qua: `pass`, `4/4`.

```powershell
python lab\benchmarks\run_product_readiness.py --target-mode prod
```

Ket qua: `blocked` boi `soak_proveout`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `276 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- Repo da trung thuc hon ve readiness: khong con fake-pass khi prove-out stale/roi rac hoac transcript vua co trace loi.
- He thong chua du product `prod` vi chua co bang chung soak lien tuc theo tieu chuan moi.

Next phase:

- chay campaign prove-out that trong cua so lien tuc, thay vi cac campaign roi rac;
- dam bao runtime service dang chay duoc restart len code moi de khong tiep tuc ghi state schema cu;
- sau khi co prove-out lien tuc, rerun product-readiness `prod`.

## Cap Nhat Runtime Service Va Product Gate 2026-04-11 07:37 ICT

Da xac nhan van de van hanh that:

- service cu tren port `8002` chay `python -m uvicorn apps.api:app --host 0.0.0.0 --port 8002`;
- service khong chay supervisor moi va health endpoint tung down sau khi restart attempt;
- sau do da bring service len lai bang `uvicorn` detached tu workspace hien tai;
- health endpoint tra `200`.

Kiem tra qua API sau khi service len lai:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8002/evals/soak-proveout/run -ContentType 'application/json' -Body '{}'
```

Ket qua: schema moi da hoat dong (`max_gap_hours`, `max_observed_gap_hours`, `gap_ok` co mat), va gate `degraded` vi gap qua lon.

Nhung runtime that hien tai van chua on dinh:

- transcript gate khi refresh that van co trace `model down`;
- promotion gate doi theo transcript gate nen tra `defer`;
- product-readiness `prod` hien tai block boi:
  - `transcript_gate`;
  - `soak_proveout`;
  - `promotion_decision`.

Artifact moi nhat:

- transcript: `runtime/outputs/transcript_grade_20260411T003651Z.md`;
- soak prove-out: `runtime/outputs/soak_proveout_20260411T003636Z.md`;
- product readiness: `runtime/outputs/product_readiness_20260411T003701Z.md`.

Verification:

```powershell
python lab\benchmarks\run_product_readiness.py --target-mode prod
```

Ket qua: `blocked`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `276 passed`, `3 warnings`, `7 subtests passed`.

Ket luan readiness hien tai:

- codebase da duoc harden hon ro ret;
- runtime service da co the chay code moi;
- nhung he thong chua du `prod` vi van thieu soak prove-out lien tuc va transcript runtime van co fail that.

Next phase can lam de dat `prod` that:

- dieu tra va tri model runtime fail trace (`model down`) o chat/transcript lane;
- chay campaign soak lien tuc dung tieu chuan moi (`max_gap_hours=2.0`);
- refresh promotion gate sau khi transcript va soak deu xanh.

## Cap Nhat Browser GUI Adapter Va Software Interaction Benchmark 2026-04-11 08:17 ICT

Da them runtime software interaction co audit va guard day du:

- `web_browser` adapter;
- `gui` adapter;
- manager chung cho tool action:
  - dry-run preview;
  - two-step confirmation token;
  - latest execution state;
  - history log;
  - pending confirmations.

Implementation:

- [ecosystem/execution/software_tools.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\execution\software_tools.py>)
  - `ToolActionManager`;
  - `ToolActionRequest`;
  - `BrowserToolAdapter`;
  - `GuiToolAdapter`.
- Browser adapter:
  - `fetch` local file / URL;
  - `open_url`.
- GUI adapter:
  - `launch_process`;
  - `list_windows`;
  - `capture_screen`;
  - `send_keys`.

API moi:

- `GET /tools/executions/latest`;
- `GET /tools/confirmations`;
- `POST /tools/execute`;
- `GET /evals/software-interaction/latest`;
- `POST /evals/software-interaction/run`.

Registry contract da duoc nang cap:

- `web_browser`: `enabled=true`, `status=available`;
- `gui`: `enabled=true`, `status=available`;
- `latest_tool_adapter_registry.json` hien tai:
  - `contract_count=7`;
  - `enabled_count=6`;
  - `overall_status=pass`.

Benchmark rieng cho software interaction:

- runner: [ecosystem/evals/software_interaction_benchmark.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\evals\software_interaction_benchmark.py>)
- CLI: [lab/benchmarks/run_software_interaction_benchmark.py](</D:\Autobot\Local Autonomous AI Ecosystem\lab\benchmarks\run_software_interaction_benchmark.py>)

Smoke benchmark da chay that:

- `browser_requires_confirmation`;
- `browser_fetch_local_fixture`;
- `browser_dry_run_preview`;
- `gui_capture_preview`;
- `gui_requires_confirmation`;
- `gui_list_windows_executes`.

Ket qua:

- `overall_status=pass`;
- `passed_cases=6/6`;
- artifact: `runtime/outputs/software_interaction_benchmark_20260411T011721Z.md`.

Verification:

```powershell
python -m pytest tests\test_software_tools.py tests\test_software_interaction_benchmark.py tests\test_tool_adapter_registry.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `57 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python lab\benchmarks\run_tool_adapter_registry.py
python lab\benchmarks\run_software_interaction_benchmark.py
```

Ket qua:

- registry: `pass`;
- software interaction benchmark: `pass`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `287 passed`, `3 warnings`, `7 subtests passed`.

Y nghia:

- JARVIS da co software interaction substrate co that, khong con dung `planned` placeholder cho browser/gui;
- chua phai full GUI autonomy product-grade, nhung da co runtime, guard, API, benchmark, va smoke path chay duoc.

Next phase:

- neu muon nang cap interaction that hon: them benchmark real `capture_screen`, `launch_process`, `send_keys` theo app fixture co kiem soat;
- sau do moi mo web automation sau hon va GUI workflow phuc tap.

## Cap Nhat Real GUI Fixture Benchmark 2026-04-11 09:10 ICT

Da nang software interaction benchmark tu muc smoke len flow GUI that co cleanup day du:

- them app fixture co kiem soat:
  - [lab/benchmarks/fixtures/gui_fixture_app.py](</D:\Autobot\Local Autonomous AI Ecosystem\lab\benchmarks\fixtures\gui_fixture_app.py>)
  - app mo window title duy nhat;
  - nhan input qua `send_keys`;
  - ghi state JSON de benchmark verify text den dung dich;
  - cho phep terminate sach sau khi test.
- mo rong GUI adapter:
  - [ecosystem/execution/software_tools.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\execution\software_tools.py>)
  - them action `terminate_process`;
  - giu process handle trong runtime de cleanup benchmark-owned process tin cay hon;
  - classify `process not found` thanh `verification_failed`.
- nang cap registry contract:
  - [ecosystem/registry/tool_contract.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\registry\tool_contract.py>)
  - `gui.capabilities` da co `terminate_process`.
- viet lai benchmark runner:
  - [ecosystem/evals/software_interaction_benchmark.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\evals\software_interaction_benchmark.py>)
  - tach browser cases va GUI cases;
  - GUI benchmark now verify:
    - `gui_capture_preview`;
    - `gui_launch_requires_confirmation`;
    - `gui_launch_fixture`;
    - `gui_window_discovery`;
    - `gui_send_keys_updates_fixture_state`;
    - `gui_capture_screen_executes`;
    - `gui_terminate_fixture`.

Ket qua benchmark GUI that tren may local:

```powershell
python lab\benchmarks\run_software_interaction_benchmark.py
```

Ket qua:

- `overall_status=pass`;
- `passed_cases=10/10`;
- co launch fixture that;
- `window_count=1`;
- text duoc gui vao fixture state file;
- screenshot duoc tao that;
- fixture process duoc terminate thanh cong.

Artifact:

- [software_interaction_benchmark_20260411T020901Z.md](</D:\Autobot\Local Autonomous AI Ecosystem\runtime\outputs\software_interaction_benchmark_20260411T020901Z.md>)
- [latest_software_interaction_benchmark.json](</D:\Autobot\Local Autonomous AI Ecosystem\runtime\state\latest_software_interaction_benchmark.json>)
- [latest_tool_adapter_registry.json](</D:\Autobot\Local Autonomous AI Ecosystem\runtime\state\latest_tool_adapter_registry.json>)

Verification:

```powershell
python -m pytest tests\test_software_tools.py tests\test_software_interaction_benchmark.py tests\test_tool_adapter_registry.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `58 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `288 passed`, `3 warnings`, `7 subtests passed`.

Y nghia:

- JARVIS hien tai da co software interaction benchmark that, khong chi smoke/mock path;
- flow `launch -> discover window -> send_keys -> capture_screen -> terminate` da chay duoc end-to-end tren local Windows session;
- he thong da tien gan hon muc GUI/browser autonomy, nhung chua co browser automation DOM-level hay multi-step app workflow.

Next phase:

- them browser workflow benchmark that hon (`open_url` + page readiness + evidence capture);
- them GUI fixture phuc tap hon cho click/shortcut/form-submit neu muon nang cap agent thao tac app that;
- sau do moi mo web automation/OS workflow benchmark cap cao hon.

### Ghi Chu Runtime Service Context

Sau khi retest qua `POST /evals/software-interaction/run` tren runtime API dang chay hidden/background, ket qua khong on dinh nhu CLI interactive:

- artifact degraded moi nhat:
  - [software_interaction_benchmark_20260411T033135Z.md](</D:\Autobot\Local Autonomous AI Ecosystem\runtime\outputs\software_interaction_benchmark_20260411T033135Z.md>)
- case roi:
  - `gui_window_discovery`;
  - `gui_send_keys_updates_fixture_state`.

Y nghia ky thuat:

- CLI interactive shell co the launch/focus/send_keys/capture/terminate day du;
- runtime API khi chay hidden/background tren Windows chua co dam bao foreground desktop control on dinh cho GUI benchmark;
- de dat GUI autonomy qua service mode, can them interactive desktop broker hoac tach GUI automation runner khoi hidden service host.

## Cap Nhat GUI Broker Va Vision Verify 2026-04-11 11:31 ICT

Da xu ly xong service-mode gap cua GUI automation bang desktop broker:

- them file-backed GUI broker:
  - [gui_broker.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\execution\gui_broker.py>)
  - `GuiBrokerClient` cho runtime service gui request;
  - `GuiBrokerService` chay trong interactive user session va xu ly desktop action that.
- `GuiToolAdapter` da ho tro broker-first routing:
  - neu broker `available=true` thi `launch_process`, `list_windows`, `capture_screen`, `send_keys`, `terminate_process` se delegate qua broker;
  - neu broker chua chay thi fallback direct nhu truoc.
- them script van hanh:
  - [run_gui_broker.py](</D:\Autobot\Local Autonomous AI Ecosystem\scripts\run_gui_broker.py>)
  - [start_gui_broker.ps1](</D:\Autobot\Local Autonomous AI Ecosystem\scripts\start_gui_broker.ps1>)
  - [install_gui_broker_task.ps1](</D:\Autobot\Local Autonomous AI Ecosystem\scripts\install_gui_broker_task.ps1>)
- them API snapshot:
  - `GET /tools/gui-broker`

Da mo duong vision verification cho screenshot:

- `LLMClient.generate()` da ho tro `images=[...]` base64 cho Ollama multimodal;
- them [vision_inspector.py](</D:\Autobot\Local Autonomous AI Ecosystem\ecosystem\execution\vision_inspector.py>);
- them role `vision_analyst` trong [models.json](</D:\Autobot\Local Autonomous AI Ecosystem\config\models.json>) va hien tai tro ve `gemma4:26b-moe-iq3xs`.

Software interaction benchmark hien tai:

- runtime API hidden mode + GUI broker + benchmark runner moi:
  - `POST /evals/software-interaction/run`
  - ket qua: `pass`, `10/10`
  - artifact: [software_interaction_benchmark_20260411T043111Z.md](</D:\Autobot\Local Autonomous AI Ecosystem\runtime\outputs\software_interaction_benchmark_20260411T043111Z.md>)
- broker snapshot:
  - [status.json](</D:\Autobot\Local Autonomous AI Ecosystem\runtime\state\gui_broker\status.json>)
  - `available=true`

Ghi chu vision:

- benchmark da goi vision path voi `vision_model=gemma4:26b-moe-iq3xs`;
- trong artifact moi nhat, `vision_supported=false`, nen screenshot verify van dang la lop best-effort khong blocking;
- nghia la duong multimodal da co trong code, nhung model/runtime thuc te hien tai chua tra duoc ket qua image grounding o benchmark nay.

Verification:

```powershell
python -m pytest tests\test_gui_broker.py tests\test_vision_inspector.py tests\test_llm_client.py tests\test_software_tools.py tests\test_software_interaction_benchmark.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `63 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `294 passed`, `3 warnings`, `7 subtests passed`.

Y nghia hien tai:

- software interaction da pass ca CLI va runtime API path;
- hidden service khong con la blocker cho GUI automation benchmark, vi desktop action da chuyen qua interactive broker;
- Gemma4 26B da duoc cap role rieng cho screenshot hard task, du hien tai vision path van chua tra ve verify that.

Next phase:

- neu muon day vision that su: test va tune multimodal runtime de `vision_supported=true`;
- them browser automation workflow benchmark that hon;
- them GUI command set phuc tap hon: click, shortcut sequence, focus recovery, va typed-form submit.

## Cap Nhat Connectors Module Ownership 2026-04-12

Muc tieu increment nay:

- mo phase 6 `connectors` thanh module pluggable co owner ro rang;
- dung mot surface chung cho API, tool runtime, va contract refresh;
- giam viec route truc tiep vao `GoogleWorkspaceConnectorManager` o nhieu diem.

Thay doi chinh:

- them `ecosystem/connectors/module.py` voi `ConnectorsModule`;
- `apps/api.py` hien tai route:
  - `GET /tools/connectors`
  - `GET /connectors/google-workspace`
  - `POST /connectors/google-workspace/refresh`
  - `POST /connectors/google-workspace/{connector_name}/oauth/start`
  - `POST /connectors/google-workspace/{connector_name}/oauth/exchange`
  qua module nay;
- `ecosystem/execution/software_tools.py` da reuse `ConnectorsModule` inject vao `ToolActionManager`, nen adapter `google_drive` va `gmail` khong con tu quan ly owner rieng;
- `ecosystem/registry/tool_contract.py` da lay readiness cua Drive/Gmail tu module surface cung owner thay vi tao path rieng truc tiep vao manager.

Y nghia hien tai:

- phase 6 da bat dau dung huong `module-first`;
- lane connectors da co aggregate boundary that su, khong con la mot nhom helper/service roi rac;
- them connector moi ve sau se it can sua ad hoc o API va tool runtime hon.

Verification:

```powershell
python -m pytest tests\test_connectors_module.py tests\test_google_workspace_connectors.py tests\test_software_tools.py tests\test_runtime_api.py tests\test_tool_adapter_registry.py -q -p no:cacheprovider
```

Ket qua: `119 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `421 passed`, `3 warnings`, `7 subtests passed`.

Buoc tiep theo hop ly nhat:

- day phase 6 them mot nac nua bang cach dua them connector manifest/loading rule ve registry theo module inventory, roi sau do moi mo phase 7 `research-self-evolution`.

## Cap Nhat Research Self Evolution + Control Plane 2026-04-12

Muc tieu increment nay:

- dong tron phase 7 `research-self-evolution` cho pass module audit hien tai;
- dong tron phase 8 `control-plane boundaries`;
- dua 2 lane con lai vao aggregate module dung pattern voi cac phase truoc.

Thay doi chinh:

- them `ecosystem/evolution/module.py` voi `ResearchSelfEvolutionModule`;
- `ecosystem/runtime/autonomy_control.py` hien tai goi autonomy cycle qua module nay, nen runtime khong con goi truc tiep lane class ngay trong controller body;
- them `ecosystem/control_plane/module.py` voi `ControlPlaneModule`;
- `apps/api.py` them:
  - `GET /tools/research-self-evolution`
  - `GET /tools/control-plane`
- `apps/api.py` cung dua `research_self_evolution` va `control_plane` vao runtime debug payload;
- route `GET /governance/canary` hien tai di qua control-plane module surface;
- them test moi:
  - `tests/test_research_self_evolution_module.py`
  - `tests/test_control_plane_module.py`

Y nghia hien tai:

- phase 7 da xong cho pass audit/refactor nay vi autonomy runtime da co stable boundary cho research/self-upgrade lane;
- phase 8 da xong cho pass audit/refactor nay vi governance, observability, serving, config, va self-model da co shared aggregate surface;
- sau increment nay, 8 luong lon cua repo deu da co module owner map ro rang o tang kien truc.

Verification da chay:

```powershell
python -m pytest tests\test_research_self_evolution_module.py tests\test_control_plane_module.py tests\test_autonomy_manager.py tests\test_upgrade_foundation.py tests\test_runtime_ops.py tests\test_runtime_api.py -q -p no:cacheprovider
```

Ket qua: `101 passed`, `3 warnings`, `7 subtests passed`.

```powershell
python -m pytest -q -p no:cacheprovider
```

Ket qua: `429 passed`, `3 warnings`, `7 subtests passed`.
