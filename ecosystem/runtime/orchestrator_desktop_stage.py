from __future__ import annotations

from typing import Any

from ecosystem.domains.action_router import TurnSurfaceDecision
from ecosystem.domains.desktop import ToolActionRequest
from ecosystem.kernel.execution_handoff import build_execution_lab_module
from ecosystem.kernel.intent import IntentDecision
from ecosystem.observability.events import emit_event
from ecosystem.runtime.kernel_router import _format_desktop_action_response
from ecosystem.runtime.orchestrator_response_stage import handle_desktop_action_response
from ecosystem.runtime.turn_handler_surface_helpers import finalize_short_circuit_turn as _finalize_short_circuit_turn


async def maybe_handle_pending_desktop_turn(
    *,
    message: str,
    session_id: str | None,
    settings,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    surface_decision: TurnSurfaceDecision,
    desktop_pending,
    is_desktop_cancel_reply,
    is_desktop_confirm_reply,
    build_desktop_plan_from_pending,
    event_emitter=emit_event,
) -> dict[str, Any] | None:
    if desktop_pending and is_desktop_cancel_reply(message):
        return _finalize_short_circuit_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            intent=IntentDecision(
                mode="execute",
                intent="desktop_action",
                complexity="low",
                needs_knowledge=False,
                needs_execution=True,
                refined_query=str(desktop_pending.get("summary") or ""),
                answer_model="desktop_action",
                confidence=1.0,
            ),
            content="Da huy desktop action dang cho xac nhan.",
            model="desktop_action",
            action="desktop_action_cancelled",
            primary_lane="tool",
            detail_key="desktop_action",
            detail_value={"status": "cancelled", "pending_action": desktop_pending},
            result_sections={"desktop_action": {"status": "cancelled", "pending_action": desktop_pending}},
            surface_metadata=surface_decision.to_metadata(),
            event_emitter=event_emitter,
        )

    if desktop_pending and is_desktop_confirm_reply(message):
        execution_module = build_execution_lab_module(
            state_dir=settings.state_dir,
            outputs_dir=settings.outputs_dir,
        )
        desktop_plan = build_desktop_plan_from_pending(desktop_pending)
        desktop_tool_result = await execution_module.execute_tool_action_async(
            ToolActionRequest(
                adapter_name=str(desktop_pending.get("adapter_name") or ""),
                action=str(desktop_pending.get("tool_action") or ""),
                target=desktop_pending.get("target"),
                parameters=dict(desktop_pending.get("parameters") or {}),
                confirmation_token=str(desktop_pending.get("confirmation_token") or ""),
                confirmed=True,
            )
        )
        desktop_response = handle_desktop_action_response(
            desktop_plan=desktop_plan,
            desktop_tool_result=desktop_tool_result,
            kb=kb,
            memory_module=memory_module,
            self_query_claim=None,
            format_desktop_action_response=_format_desktop_action_response,
            event_emitter=event_emitter,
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
                intent="desktop_action",
                complexity="low",
                needs_knowledge=False,
                needs_execution=True,
                refined_query=str(desktop_pending.get("summary") or ""),
                answer_model="desktop_action",
                confidence=1.0,
            ),
            content=str(desktop_response.get("content") or ""),
            model="desktop_action",
            action="desktop_action_confirmed",
            primary_lane="tool",
            detail_key="desktop_action",
            detail_value=desktop_tool_result,
            result_sections={"desktop_action": desktop_tool_result},
            surface_metadata=surface_decision.to_metadata(),
            event_emitter=event_emitter,
        )

    return None
