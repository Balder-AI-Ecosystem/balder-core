# JARVIS Route Envelope Contract - 2026-05-03
 
## Problem
 
The old routing flow selected a `surface` first, and then allowed each lane planner to reinterpret the same raw user message. In practice, this caused route drift:
 
- A calendar request containing "do not send email" could be pushed into the email sending path.
- A command to read a specific URL could be transformed into a general web search.
- A LAB sandbox prompt could be classified as a desktop task or a knowledge/reasoning problem.
- When a handler was missing, the system could fall back to chat/reasoning, masking actual routing bugs.
 
The fix is to create a single canonical executor contract after the Balder/surface router step: `RouteEnvelope`.
 
## Contract
 
`ecosystem/domains/action_router/route_envelope.py` defines:
 
```text
intent_class
action_surface
capability_group
endpoint
arguments
confidence
constraints
risk_level
needs_confirmation
requires_execution
blocked_reason
routing_source
```
 
`route_turn_surface()` attaches this object to `TurnSurfaceDecision.route_envelope` and exports the same metadata under the names `route_envelope`, `route_endpoint`, and `route_capability_group`.
 
## Current Routing Flow Diagram
 
The diagram below describes the actual current routing flow from the `orchestrator` through `route_turn_surface()` to the handlers and final stage:
 
```text
+----------------------------------------------------------------------------------+
| Input: message + session_id + chat_mode                                          |
+-------------------------------------------+--------------------------------------+
                                            |
                                            v
+----------------------------------------------------------------------------------+
| prepare_turn_preflight                                                           |
| - prior_turns / turn_note / recent_context                                       |
+-------------------------------------------+--------------------------------------+
                                            |
                                            v
+----------------------------------------------------------------------------------+
| route_turn_surface()                                                             |
| - desktop_plan / office_matched / web_matched / entry / Balder plan              |
| - build + reduce RouteEnvelope                                                   |
+-------------------------------------------+--------------------------------------+
                                            |
                                            v
+----------------------------------------------------------------------------------+
| SurfaceDecision + RouteEnvelope                                                  |
| action_surface + endpoint + capability_group + requires_execution + constraints  |
+-------------------------------------------+--------------------------------------+
                                            |
        +--------------------+--------------+------------------+------------------+
        |                    |                                 |                  |
        v                    v                                 v                  v
  [route.blocked]      [surface=chat]                   [surface=office]   [surface=web]
  return immediately   continue to stage                try_handle_office   try_handle_navigation
  route_blocked        chat / self / gate               - priority envelope - priority envelope
                                                     |  - miss -> fail-closed
                                                     |  - miss + requires   - miss + requires
                                                     |    execution ->        execution ->
                                                     |    route_dispatch_     route_dispatch_
                                                     |    failed              failed
                                                     |
                                                     +------------------------------------------+
 
        +-----------------------------+-------------------------------+
        |                                                             |
        v                                                             v
  [surface=lab + endpoint=lab.sandbox.run]                     [workflow]
  - read LAB runtime readiness                                 run step by step
  - if not ready -> lab_runtime_blocked                        via _run_turn_traced
  - if ready -> continue normal execution path                 and merge results
    (no longer short-circuits `lab_runtime_ready`)
 
                                            |
                                            v
+----------------------------------------------------------------------------------+
| If not returned in the above branches                                            |
| - pending desktop confirm/cancel                                                 |
| - run_self_model_prelude                                                         |
| - run_analysis_and_reasoning_stage                                               |
| - control gate / direct self / desktop tool / general answer                     |
+-------------------------------------------+--------------------------------------+
                                            |
                                            v
+----------------------------------------------------------------------------------+
| finalize_kernel_turn                                                             |
| - content + model + turn_routing + turn_result + dashboard metadata              |
+----------------------------------------------------------------------------------+
```
 
Summary by group:
 
- `route_turn_surface()` is a shim that collects signals and calls the reducer.
- `reduce_route()` in `ecosystem/domains/action_router/reducer.py` is the sole `surface` decision point.
- `RouteEnvelope` is the canonical contract that Office/Web/LAB read before re-planning.
- If a route requires execution but the handler is missing, the system fails closed with `route_dispatch_failed`.
- LAB currently only short-circuits when the runtime is not ready (`lab_runtime_blocked`). If the runtime is ready, the turn continues into the normal experiment/LAB execution branch.
- If no action branch triggers an early return, the turn proceeds to self-model + intent/control + reasoning stage.
 
## Canonical Endpoint Rules
 
- `office.email + email.send` with explicit sending constraints will be changed to:
  - `office.calendar_agenda` if the message asks about calendar/agenda.
  - `route.blocked` in other cases.
- `office.calendar + calendar.read` is standardized to `office.calendar_agenda`.
- `office.email + email.read` is standardized to `office.email_triage`.
- `office.email + email.stats` is standardized to `office.email_stats_today`.
- A web URL with intent to read/fetch/summarize/analyze is mapped to `web.read.target`.
- `web.search.general` is standardized to the supported endpoint `web.search.news`.
- Smoke/verify prompts for the LAB sandbox are mapped to `lab.sandbox.run`.
 
## Dispatch Rules
 
- Office and web handlers both receive the `route_envelope`.
- If the envelope has already selected an office/web endpoint, the lane handler will prioritize it before calling the old lane-specific planner.
- `orchestrator` no longer performs cross-fallbacks between `office -> web` or `web -> office` when a handler is missing.
- A clear lexical Office match still reports `routing_source=office_router` for backward compatibility, but the attached `route_envelope` is the actual endpoint contract consumed by the Office handler.
- `web.read.target` prioritizes `route_envelope.arguments.target_hint` before re-parsing the raw message.
- `lab.sandbox.run` checks LAB runtime readiness before entering the full LAB loop. If Docker/LAB writable is not ready, the turn returns `lab_runtime_blocked` with the runtime reason and route envelope.
- If the writable LAB is ready, the route stage must not end the turn early; it must return control to the downstream LAB execution branch.
- If the selected route requires execution and the selected handler returns a miss, the orchestrator returns `route_dispatch_failed` instead of falling back to chat/reasoning.
- `route.blocked` returns immediately with the blocking reason.
 
## Dashboard Event Separation
 
`/chat/events?session_id=...` now strictly filters by `session_id`.
The `ACTION_ROUTER` event includes the active session ID so that dashboard tracing is not mixed with other turns.
 
## Regression Testing
 
Key tests have been added/updated:
 
- `tests/routing/core/test_action_surface_router.py`
- `tests/routing/runtime/test_chat_multi_turn_routing.py`
- `tests/routing/core/test_balder_v5_router_mapping.py`
- `tests/routing/core/test_intent_router.py`
- `tests/routing/core/test_self_model_router.py`
- `tests/routing/runtime/test_office_turns.py`
- `tests/routing/runtime/test_web_search_flow.py`
 
Verified command:
 
```text
python -m pytest tests/routing/core/test_action_surface_router.py tests/routing/core/test_balder_v5_router_mapping.py tests/routing/core/test_intent_router.py tests/routing/core/test_self_model_router.py tests/routing/runtime/test_office_turns.py tests/routing/runtime/test_web_search_flow.py tests/routing/runtime/test_chat_multi_turn_routing.py -q
```
 
Result: `103 passed`.
 
`python -m py_compile ...` could not complete because Python could not replace existing `__pycache__` files in the sandbox (`WinError 5 Access is denied`).
 
## Update 2026-05-03 after Route Cleanup
 
Following the routing cleanup:
 
- `surfaces.py` no longer acts as a master router with long if-else chains; it has become a shim that collects signals and calls `reduce_route()`.
- `reducer.py` is the new routing authority.
- `orchestrator.py` owns dispatch and fail-closed policies, not routing truth.
- `office_turns.py` and `turn_handlers.py` are locked by tests to prevent re-planning if a valid `route_envelope` exists.
- `TurnRoutingSnapshot.secondary_surfaces` only holds telemetry value and is no longer a basis for office/web cross-fallbacks in the runtime path.
 
Additional updates after runtime stage split:
 
- `run_route_stage()` handles blocked/lab/workflow gates early before entering the reasoning stage.
- Surface `office` and `web` dispatch in contract-only mode on the orchestrator path (`allow_route_replanning=False`).
- If a handler miss occurs while the envelope requires execution, the runtime returns `route_dispatch_failed` with a `turn_routing` snapshot.
- The final result includes top-level `turn_routing` and routing metadata so the dashboard/API can accurately reconstruct the execution journey.
