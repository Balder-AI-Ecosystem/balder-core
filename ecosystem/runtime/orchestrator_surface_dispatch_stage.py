from __future__ import annotations

from ecosystem.runtime.orchestrator_surface_helpers import (
    route_dispatch_failure_turn,
    run_office_surface_handler,
    run_web_surface_handler,
    with_routing_metadata,
)


async def maybe_dispatch_surface_turn(
    *,
    message: str,
    session_id: str | None,
    settings,
    turn_note: dict,
    history,
    kb,
    memory_module,
    prior_turns: list,
    navigation_memory,
    client,
    models,
    surface_decision,
    routing_snapshot,
    emit_event,
    update_trace_metadata,
    try_handle_office_turn,
    office_is_confirmation_only,
    try_handle_navigation_turn,
    finalize_short_circuit_turn,
    build_execution_lab_module,
    format_model_error,
):
    if surface_decision.action_surface == "office":
        office_outcome = await run_office_surface_handler(
            try_handle_office_turn=try_handle_office_turn,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            settings=settings,
            prior_turns=prior_turns,
            is_confirmation_only=office_is_confirmation_only,
            route_envelope=getattr(surface_decision, "route_envelope", {}),
            allow_route_replanning=False,
            event_emitter=emit_event,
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
        emit_event(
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
            finalize_short_circuit_turn=finalize_short_circuit_turn,
            event_emitter=emit_event,
        )

    if surface_decision.action_surface == "web":
        execution_module = build_execution_lab_module(
            state_dir=settings.state_dir,
            outputs_dir=settings.outputs_dir,
        )
        navigation_outcome = await run_web_surface_handler(
            try_handle_navigation_turn=try_handle_navigation_turn,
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
            event_emitter=emit_event,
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
        emit_event(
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
            finalize_short_circuit_turn=finalize_short_circuit_turn,
            event_emitter=emit_event,
        )

    return None