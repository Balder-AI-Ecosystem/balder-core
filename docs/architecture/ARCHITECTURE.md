# JARVIS System Architecture
 
Updated: 2026-05-03
 
This document is a summary of the overall architecture. For specific routing documentation, see:
 
- `docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md`
- `docs/architecture/JARVIS_ROUTE_ENVELOPE_CONTRACT_20260503.md`
 
## Overview
 
JARVIS is a local-first runtime for chat, action execution, web/office/desktop automation, self-modeling, and autonomy cycles.
 
Main processing flow:
 
```text
entry surface (API/CLI)
  -> runtime orchestrator
  -> action router
  -> lane executor / reasoning stage
  -> finalization + history + observability
```
 
## Main Layers
 
### Entry Points
 
- `apps/api.py`
- `apps/cli.py`
 
### Runtime Orchestration
 
- `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/kernel_prelude.py`
- `ecosystem/runtime/orchestrator_route_stage.py`
- `ecosystem/runtime/orchestrator_desktop_stage.py`
- `ecosystem/runtime/orchestrator_reasoning_stage.py`
- `ecosystem/runtime/orchestrator_finalize_stage.py`
- `ecosystem/runtime/orchestrator_self_query.py`
- `ecosystem/runtime/orchestrator_prompt_utils.py`
- `ecosystem/runtime/kernel_router.py`
- `ecosystem/runtime/turn_handlers.py`
- `ecosystem/runtime/office_turns.py`
 
### Action Routing
 
- `ecosystem/domains/action_router/reducer.py`
- `ecosystem/domains/action_router/surfaces.py`
- `ecosystem/domains/action_router/route_envelope.py`
- `ecosystem/domains/action_router/balder_v5_router.py`
- `ecosystem/domains/action_router/entry_router.py`
 
### Domain Execution
 
- `ecosystem/domains/web/`
- `ecosystem/domains/office/`
- `ecosystem/domains/desktop/`
- `ecosystem/domains/memory/`
 
### Intelligence
 
- `ecosystem/intelligence/llm_serving/`
- `ecosystem/intelligence/self_model/`
- `ecosystem/intelligence/agents/`
- `ecosystem/intelligence/graph/`
 
### Governance and Observability
 
- `ecosystem/governance_layer/`
- `ecosystem/observability/`
 
## Current Routing Architecture
 
The routing has been cleaned up according to these principles:
 
1. `reduce_route()` is the sole routing authority.
2. `surfaces.py` only collects signals, builds `RouteEnvelope`, calls the reducer, and then returns `TurnSurfaceDecision`.
3. `orchestrator.py` only dispatches based on `TurnSurfaceDecision`.
4. `office_turns.py` and `turn_handlers.py` must not re-plan the lane if a valid `route_envelope` already exists.
5. If a route requires execution but the handler is missing, the runtime returns `route_dispatch_failed` instead of silently falling back to another lane.
 
### Routing Flow
 
```text
message
  -> prepare_turn_preflight()
  -> route_turn_surface()
       -> collect signals
       -> reduce_route()
  -> run_route_stage()
  -> TurnSurfaceDecision
  -> dispatch by surface
  -> pending desktop stage
  -> reasoning stage bundle
  -> finalize_reasoning_stage()
```
 
### Available Surfaces
 
- `chat`
- `office`
- `web`
- `desktop`
- `lab`
- `workflow`
- `blocked`
 
### Route Contract
 
`RouteEnvelope` is the canonical contract passed down. Key fields include:
 
- `intent_class`
- `action_surface`
- `capability_group`
- `endpoint`
- `arguments`
- `constraints`
- `needs_confirmation`
- `requires_execution`
- `blocked_reason`
- `routing_source`
 
## Control Flow
 
### Orchestrator
 
- Owns the runtime control flow.
- Does not own the routing truth.
- Owns the stage order and fail-closed policy when an executor cannot handle the selected endpoint.
- Merges `turn_routing` and `turn_result` into the final result for API/dashboard readers.
 
### Reducer
 
- Owns the routing truth.
- Resolves signals into a `RouteDecision`.
- Finalizes `action_surface`, `handler_family`, and `routing_source`.
 
### Executors
 
- Own the endpoint execution.
- Must not re-route raw messages.
 
### Routing Telemetry
 
- `turn_routing` is an observational snapshot, not a control contract.
- If secondary surfaces need to be recorded, use neutral fields:
  - `secondary_surface_observed`
  - `secondary_surface_status`
  - `secondary_surface_used`
- The legacy alias `fallback_surface_*` is only kept for backward compatibility with historical data and older consumers.
 
## Test Layout for Routing
 
All routing tests have been grouped into:
 
- `tests/routing/core/`
- `tests/routing/runtime/`
- `tests/routing/contracts/`
 
README:
 
- `tests/routing/README.md`
 
Routing suite command:
 
```text
python -m pytest tests/routing/core tests/routing/runtime tests/routing/contracts -q
```
 
Current Results:
 
```text
152 passed
```
 
## Scope Notes
 
- The runtime orchestrator prompt bundle has been successfully separated by stage ownership:
  - `tests/runtime/test_orchestrator_prompt_sync.py`
  - `tests/runtime/test_orchestrator_web_stage.py`
  - `tests/runtime/test_orchestrator_desktop_stage.py`
  - `tests/runtime/test_orchestrator_control_stage.py`
  - `tests/runtime/test_orchestrator_finalize_stage.py`
  - `tests/runtime/test_orchestrator_self_model_stage.py`
- Final validation for this family: `77 passed`.
- This document is simplified. Detailed routing information is in the two specialized routing documents mentioned above.
 
## Ownership Update 2026-05-03
 
Important ownership moves in the current code:
 
- LLM serving is located at `ecosystem/intelligence/llm_serving/`.
- Self-model is located at `ecosystem/intelligence/self_model/`.
- Agent groups for LAB and reasoning are at `ecosystem/intelligence/agents/`.
- Memory, web, office, and desktop control are under `ecosystem/domains/*`.
- LAB runtime inspection, sandbox wiring, and skill-repo handoff go through `ecosystem/skills/`.
 
Architectural Implications:
 
- `orchestrator.py` remains the entry coordinator but no longer holds all helper prompt/self-query/pending/finish logic as before.
- The runtime flow now follows stage ownership more clearly, and the runtime orchestrator prompt bundle has been separated by stage ownership at the test level.
