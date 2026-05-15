# JARVIS Routing Architecture
 
Updated: 2026-05-03
 
This document describes the router currently running in the code after the core routing cleanup. The goal is to maintain a single source of routing truth, eliminate cross-rerouting, and force handlers to respect the contract instead of re-planning.
 
## Architecture Summary
 
- `ecosystem/domains/action_router/reducer.py`
  - Contains `RouteSignalBundle`, `RouteDecision`, and `reduce_route()`.
  - This is the current routing authority.
- `ecosystem/domains/action_router/surfaces.py`
  - Acts as a shim to collect signals, build `RouteEnvelope`, call `reduce_route()`, and return `TurnSurfaceDecision`.
- `ecosystem/domains/action_router/route_envelope.py`
  - Standardizes the contract: `intent_class -> capability_group -> endpoint -> constraints -> execution flags`.
- `ecosystem/runtime/orchestrator.py`
  - Only coordinates based on `TurnSurfaceDecision` and `route_envelope`.
  - No longer performs cross-fallbacks between `office <-> web` when a handler is missing.
- `ecosystem/runtime/office_turns.py`
  - If a valid `route_envelope` is received, executes according to the envelope.
  - Must not re-plan the office lane for the same turn.
- `ecosystem/runtime/turn_handlers.py`
  - If a valid `route_envelope` is received, executes according to the web envelope.
  - Must not re-plan the web lane for the same turn.
 
## Current Routing Flow
 
```text
message
  -> prepare_turn_preflight()
  -> route_turn_surface()
       -> plan_desktop_route()
       -> matches_office_turn()
       -> matches_web_turn()
       -> classify_entry_module()
       -> detect_workflow_chain()
       -> plan_balder_v5_route()
       -> build_route_envelope()
       -> reduce_route()
  -> TurnSurfaceDecision + RouteEnvelope
  -> orchestrator dispatch by action_surface
       -> office handler
       -> web handler
       -> lab fast gate
       -> chat / stage / self-model
  -> finalize_kernel_turn()
```
 
## Architectural Principles
 
1. If the runtime is ready -> the route stage passes the readiness gate and continues into the appropriate LAB lane; `lab_runtime_ready` is no longer the default short-circuit in `/chat`.
2. `RouteEnvelope` is the canonical contract passed to the executor.
3. `orchestrator` owns the control flow, not the routing truth.
4. `office_turns.py` and `turn_handlers.py` only execute the selected endpoint.
5. If a route requires execution but the handler is missing, the system fails closed with `route_dispatch_failed`.
 
## Routing Authority
 
`reduce_route()` receives a `RouteSignalBundle` consisting of:
 
- `message`
- `mode_override`
- `entry`
- `preflight`
- `balder`
- `workflow`
- `self_repair`
- `desktop`
- `route_envelope`
 
The reducer returns a `RouteDecision` consisting of:
 
- `turn_kind`
- `action_surface`
- `domain_bucket`
- `handler_family`
- `routing_source`
- `matched`
- `workflow_steps`
- `route_envelope`
 
Branches currently being finalized by the reducer:
 
- `manual_chat_mode`
- `blocked`
- `workflow`
- `chat`
- `office`
- `web`
- `desktop`
- `lab`
- `self_repair override`
 
## Current Dispatch Policy
 
### Office
 
- `orchestrator` calls `_run_office_surface_handler()`.
- If the handler returns a dict -> `handled`.
- If the handler returns `None` -> `miss`, `retryable=False`.
- If `route_envelope.requires_execution=true` and the endpoint starts with `office.` -> fail-closed, returns `route_dispatch_failed`.
 
### Web
 
- `orchestrator` calls `_run_web_surface_handler()`.
- If the handler returns a dict -> `handled`.
- If the handler returns `None` -> `miss`, `retryable=False`.
- If `route_envelope.requires_execution=true` and the endpoint starts with `web.` -> fail-closed, returns `route_dispatch_failed`.
 
### Lab
 
- `lab.sandbox.run` is gated by the runtime readiness cache.
- If the runtime is blocked -> quickly returns `lab_runtime_blocked`.
- If the runtime is ready -> the route stage passes the readiness gate and continues into the appropriate LAB lane; `lab_runtime_ready` is no longer the default short-circuit in `/chat`.
 
## Differences from Old Architecture
 
- No more silent `office -> web` fallbacks.
- No more silent `web -> office` fallbacks.
- Office/web handlers do not reinterpret raw messages if a valid `route_envelope` exists.
- `manual_chat_mode` is finalized early by the reducer; desktop pending states do not hijack the lane.
- `routing_source` prioritizes `route_envelope` / Balder reasoning instead of allowing lanes to re-interpret the intent.
 
## Source of Truth Files
 
- `ecosystem/domains/action_router/reducer.py`
- `ecosystem/domains/action_router/surfaces.py`
- `ecosystem/domains/action_router/route_envelope.py`
- `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/office_turns.py`
- `ecosystem/runtime/turn_handlers.py`
 
## Locked Regressions
 
The current routing cleanup is locked by the following tests:
 
- `tests/routing/core/test_action_surface_router.py`
- `tests/routing/core/test_balder_v5_router_mapping.py`
- `tests/routing/core/test_intent_router.py`
- `tests/routing/core/test_self_model_router.py`
- `tests/routing/runtime/test_office_turns.py`
- `tests/routing/runtime/test_web_search_flow.py`
- `tests/routing/runtime/test_chat_multi_turn_routing.py`
 
Command executed:
 
```text
python -m pytest tests/routing/core/test_action_surface_router.py tests/routing/core/test_balder_v5_router_mapping.py tests/routing/core/test_intent_router.py tests/routing/core/test_self_model_router.py tests/routing/runtime/test_office_turns.py tests/routing/runtime/test_web_search_flow.py tests/routing/runtime/test_chat_multi_turn_routing.py -q
```
 
Results:
 
```text
103 passed
```
 
## Remaining Limits
 
- The runtime orchestrator prompt bundle has been separated by stage ownership into:
  - `tests/runtime/test_orchestrator_prompt_sync.py`
  - `tests/runtime/test_orchestrator_web_stage.py`
  - `tests/runtime/test_orchestrator_desktop_stage.py`
  - `tests/runtime/test_orchestrator_control_stage.py`
  - `tests/runtime/test_orchestrator_finalize_stage.py`
  - `tests/runtime/test_orchestrator_self_model_stage.py`
- Final validation for this family: `77 passed`.
- `TurnRoutingSnapshot.secondary_surfaces` still exists for telemetry but is no longer the basis for cross-fallbacks between office and web in the runtime path.
- The current router is still single-turn, single-surface. Multi-step mixed-surface workflows are a separate challenge.
