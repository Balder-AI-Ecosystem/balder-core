from __future__ import annotations

from typing import Any

from ecosystem.domains.action_router import HandlerOutcome, TurnRoutingSnapshot, TurnSurfaceDecision
from ecosystem.kernel.intent import IntentDecision


async def run_office_surface_handler(*, try_handle_office_turn, **kwargs) -> HandlerOutcome:
    result = await try_handle_office_turn(**kwargs)
    if isinstance(result, dict):
        return HandlerOutcome(status="handled", result=result, reason="office_handler_handled")
    return HandlerOutcome(
        status="miss",
        result=None,
        reason="office_handler_returned_none",
        retryable=False,
    )


async def run_web_surface_handler(*, try_handle_navigation_turn, **kwargs) -> HandlerOutcome:
    result = await try_handle_navigation_turn(**kwargs)
    if isinstance(result, dict):
        return HandlerOutcome(status="handled", result=result, reason="navigation_handler_handled")
    return HandlerOutcome(
        status="miss",
        result=None,
        reason="navigation_handler_returned_none",
        retryable=False,
    )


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
    finalize_short_circuit_turn,
    event_emitter,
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
    return finalize_short_circuit_turn(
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