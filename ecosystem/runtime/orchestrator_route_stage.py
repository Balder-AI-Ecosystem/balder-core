from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ecosystem.domains.action_router import TurnRoutingSnapshot, TurnSurfaceDecision
from ecosystem.kernel.intent import IntentDecision
from ecosystem.observability.events import emit_event
from ecosystem.runtime.turn_handler_surface_helpers import finalize_short_circuit_turn as _finalize_short_circuit_turn


def with_routing_metadata(
    result: dict[str, Any] | None,
    *,
    surface_decision: TurnSurfaceDecision,
    routing_snapshot: TurnRoutingSnapshot,
) -> dict[str, Any]:
    payload = dict(result or {})
    for key, value in surface_decision.to_metadata().items():
        payload[key] = value
    payload["turn_routing"] = routing_snapshot.to_result_dict()
    return payload


def route_requires_dispatch(surface_decision: TurnSurfaceDecision, surface: str) -> bool:
    envelope = dict(getattr(surface_decision, "route_envelope", {}) or {})
    endpoint = str(envelope.get("endpoint") or "").strip().lower()
    if not bool(envelope.get("requires_execution")):
        return False
    return endpoint.startswith(f"{surface}.")


def route_dispatch_failure_turn(
    *,
    history,
    kb,
    memory_module,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    surface_decision: TurnSurfaceDecision,
    routing_snapshot: TurnRoutingSnapshot,
    handler_reason: str,
    event_emitter=emit_event,
) -> dict[str, Any]:
    envelope = dict(getattr(surface_decision, "route_envelope", {}) or {})
    endpoint = str(envelope.get("endpoint") or "").strip() or "unknown"
    route_error = {
        "status": "failed",
        "reason": "route_dispatch_failed",
        "endpoint": endpoint,
        "handler_reason": handler_reason,
        "route_envelope": envelope,
        "turn_routing": routing_snapshot.to_result_dict(),
    }
    content = (
        f"Route `{endpoint}` da duoc chon nhung executor khong xu ly duoc "
        f"({handler_reason}). Da dung fail-closed de tranh roi xuong reasoning sai lane."
    )
    return _finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=IntentDecision(
            mode="execute",
            intent="route_dispatch_failed",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query=message,
            answer_model="route_envelope",
            confidence=float(envelope.get("confidence") or 0.0),
        ),
        content=content,
        model="route_envelope",
        action="route_dispatch_failed",
        primary_lane="route",
        detail_key="route_error",
        detail_value=route_error,
        result_sections={"route_error": route_error, "turn_routing": routing_snapshot.to_result_dict()},
        surface_metadata=surface_decision.to_metadata(),
        execution_failure_reason="route_dispatch_failed",
        event_emitter=event_emitter,
    )


def cached_lab_runtime_block(settings, route_envelope: dict[str, Any]) -> dict[str, Any] | None:
    try:
        path = Path(settings.state_dir) / "lab_runtime.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    configured_mode = str(getattr(settings, "lab_sandbox_mode", "") or "").strip().lower()
    cached_requested_mode = str(payload.get("requested_mode") or "").strip().lower()
    if configured_mode and cached_requested_mode and cached_requested_mode != configured_mode:
        return None
    if bool(payload.get("writable_lab_ready")):
        return None
    reason = str(payload.get("reason") or "lab_runtime_not_ready").strip()
    if not reason:
        reason = "lab_runtime_not_ready"
    return {
        "status": "blocked",
        "requested_mode": str(payload.get("requested_mode") or ""),
        "effective_mode": str(payload.get("effective_mode") or "subprocess"),
        "writable_lab_ready": False,
        "supports_self_mutation": bool(payload.get("supports_self_mutation", False)),
        "reason": reason,
        "runtime_state_path": str(path),
        "route_envelope": route_envelope,
        "cached": True,
    }


async def dispatch_office_surface(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    settings,
    prior_turns: list[dict[str, Any]],
    is_confirmation_only,
    surface_decision: TurnSurfaceDecision,
    routing_snapshot: TurnRoutingSnapshot,
    run_office_surface_handler,
    update_trace_metadata,
    event_emitter=emit_event,
) -> dict[str, Any]:
    office_outcome = await run_office_surface_handler(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        settings=settings,
        prior_turns=prior_turns,
        is_confirmation_only=is_confirmation_only,
        route_envelope=getattr(surface_decision, "route_envelope", {}),
        allow_route_replanning=False,
        event_emitter=event_emitter,
    )
    if office_outcome.handled:
        routing_snapshot.mark_office_handler_handled()
        update_trace_metadata(metadata=routing_snapshot.to_metadata())
        return with_routing_metadata(
            office_outcome.result,
            surface_decision=surface_decision,
            routing_snapshot=routing_snapshot,
        )
    routing_snapshot.mark_office_handler_missed(reason=office_outcome.reason or "office_handler_returned_none")
    update_trace_metadata(metadata=routing_snapshot.to_metadata())
    event_emitter(
        "progress",
        {
            "step": "ROUTING_OFFICE_HANDLER_MISS",
            "message": (
                "Surface=office nhung try_handle_office_turn tra ve None; "
                "dung fail-closed theo RouteEnvelope."
            ),
            "turn_routing": routing_snapshot.to_result_dict(),
        },
    )
    return route_dispatch_failure_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        surface_decision=surface_decision,
        routing_snapshot=routing_snapshot,
        handler_reason=office_outcome.reason or "office_handler_returned_none",
        event_emitter=event_emitter,
    )


async def dispatch_web_surface(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    settings,
    memory_module,
    client,
    models: dict[str, str],
    kb,
    history,
    navigation_memory,
    format_model_error,
    surface_decision: TurnSurfaceDecision,
    routing_snapshot: TurnRoutingSnapshot,
    run_web_surface_handler,
    update_trace_metadata,
    event_emitter=emit_event,
) -> dict[str, Any]:
    execution_module = build_execution_lab_module(
        state_dir=settings.state_dir,
        outputs_dir=settings.outputs_dir,
    )
    navigation_outcome = await run_web_surface_handler(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        settings=settings,
        memory_module=memory_module,
        execution_module=execution_module,
        client=client,
        models=models,
        kb=kb,
        history=history,
        navigation_memory=navigation_memory,
        format_model_error=format_model_error,
        route_envelope=getattr(surface_decision, "route_envelope", {}),
        allow_route_replanning=False,
        event_emitter=event_emitter,
    )
    if navigation_outcome.handled:
        routing_snapshot.mark_web_navigation_handled()
        update_trace_metadata(metadata=routing_snapshot.to_metadata())
        return with_routing_metadata(
            navigation_outcome.result,
            surface_decision=surface_decision,
            routing_snapshot=routing_snapshot,
        )
    routing_snapshot.mark_web_navigation_missed(reason=navigation_outcome.reason or "navigation_handler_returned_none")
    update_trace_metadata(metadata=routing_snapshot.to_metadata())
    event_emitter(
        "progress",
        {
            "step": "ROUTING_WEB_NAVIGATION_MISS",
            "message": (
                "Surface=web nhung try_handle_navigation_turn tra ve None; "
                "dung fail-closed theo RouteEnvelope."
            ),
            "turn_routing": routing_snapshot.to_result_dict(),
        },
    )
    return route_dispatch_failure_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        surface_decision=surface_decision,
        routing_snapshot=routing_snapshot,
        handler_reason=navigation_outcome.reason or "navigation_handler_returned_none",
        event_emitter=event_emitter,
    )


async def run_route_stage(
    *,
    message: str,
    session_id: str | None,
    task_id: str | None,
    settings,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    surface_decision: TurnSurfaceDecision,
    routing_snapshot: TurnRoutingSnapshot,
    build_sandbox_runner,
    run_turn_traced,
    event_emitter=emit_event,
) -> dict[str, Any] | None:
    emit = event_emitter
    normalized_message = str(message or "").strip().lower()
    is_external_benchmark_task = normalized_message.startswith("benchmark_mode: external_repo_task")

    if surface_decision.action_surface == "blocked":
        route_envelope = dict(surface_decision.route_envelope or {})
        blocked_reason = str(route_envelope.get("blocked_reason") or "Route bi chan boi constraint cua user.").strip()
        return _finalize_short_circuit_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            intent=IntentDecision(
                mode="execute",
                intent="route_blocked",
                complexity="low",
                needs_knowledge=False,
                needs_execution=False,
                refined_query=message,
                answer_model="route_envelope",
                confidence=float(route_envelope.get("confidence") or 0.0),
            ),
            content=blocked_reason,
            model="route_envelope",
            action="route_blocked",
            primary_lane="route",
            detail_key="route_blocked",
            detail_value={"status": "blocked", "route_envelope": route_envelope},
            result_sections={
                "route_blocked": {"status": "blocked", "route_envelope": route_envelope},
                "turn_routing": routing_snapshot.to_result_dict(),
            },
            surface_metadata=surface_decision.to_metadata(),
            execution_failure_reason="route_blocked",
            event_emitter=emit,
        )

    if (
        surface_decision.action_surface == "lab"
        and route_requires_dispatch(surface_decision, "lab")
        and not is_external_benchmark_task
    ):
        route_envelope = dict(surface_decision.route_envelope or {})
        lab_detail = cached_lab_runtime_block(settings, route_envelope)
        if lab_detail is None:
            sandbox = build_sandbox_runner(mode=settings.lab_sandbox_mode, docker_image=settings.lab_docker_image)
            lab_runtime = sandbox.runtime_status
            lab_detail = {
                "status": "blocked" if not lab_runtime.writable_lab_ready else "available",
                "requested_mode": lab_runtime.requested_mode,
                "effective_mode": lab_runtime.effective_mode,
                "writable_lab_ready": lab_runtime.writable_lab_ready,
                "supports_self_mutation": lab_runtime.supports_self_mutation,
                "reason": lab_runtime.reason,
                "runtime_state_path": sandbox.runtime_state_path,
                "route_envelope": route_envelope,
                "cached": False,
            }
        effective_mode = str(lab_detail.get("effective_mode") or "").strip().lower()
        if not lab_detail.get("writable_lab_ready") and effective_mode not in {"subprocess", "read_only", "readonly"}:
            content = (
                "Route `lab.sandbox.run` da duoc chon nhung LAB runtime chua san sang: "
                f"{lab_detail.get('reason')}. Da dung fail-closed de tranh roi vao LAB loop cham/sai lane."
            )
            return _finalize_short_circuit_turn(
                history=history,
                kb=kb,
                memory_module=memory_module,
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                intent=IntentDecision(
                    mode="execute",
                    intent="lab_runtime_blocked",
                    complexity="low",
                    needs_knowledge=False,
                    needs_execution=False,
                    refined_query=message,
                    answer_model="route_envelope",
                    confidence=float(route_envelope.get("confidence") or 0.0),
                ),
                content=content,
                model="route_envelope",
                action="lab_runtime_blocked",
                primary_lane="route",
                detail_key="lab_runtime",
                detail_value=lab_detail,
                result_sections={"lab_runtime": lab_detail, "turn_routing": routing_snapshot.to_result_dict()},
                surface_metadata=surface_decision.to_metadata(),
                execution_failure_reason="lab_runtime_blocked",
                event_emitter=emit,
            )
        return None

    if surface_decision.action_surface == "workflow" and surface_decision.workflow_steps:
        combined_detail = []
        combined_artifacts = {}
        for step_idx, step_msg in enumerate(surface_decision.workflow_steps):
            emit("progress", {"step": f"WORKFLOW_STEP_{step_idx+1}", "message": f"Executing step: {step_msg}"})
            try:
                step_result = await run_turn_traced(
                    message=step_msg,
                    session_id=session_id,
                    chat_mode="auto",
                )
                content = step_result.get("content", "")
                if not content:
                    content = step_result.get("detail", "")
                combined_detail.append(f"[{step_idx+1}] {step_msg}:\n{content}")
                if "artifacts" in step_result:
                    combined_artifacts[f"step_{step_idx+1}"] = step_result["artifacts"]
            except Exception as exc:
                combined_detail.append(f"[{step_idx+1}] {step_msg}:\nError: {exc}")

        return {
            "task_id": task_id,
            "status": "completed",
            "detail": "\n\n".join(combined_detail),
            "artifacts": combined_artifacts,
            "failure_category": None,
            "module_name": "ecosystem.runtime",
            "capability": "chat.turn",
            "evidence": {},
            "next_actions": [],
        }

    return None
