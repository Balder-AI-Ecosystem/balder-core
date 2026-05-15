from __future__ import annotations

import asyncio


async def maybe_handle_pre_route_short_circuit(
    *,
    message: str,
    session_id: str | None,
    normalized_message: str,
    turn_note: dict,
    history,
    kb,
    memory_module,
    settings,
    router_correction,
    finalize_short_circuit_turn,
    get_dashboard_live_demo_payload,
    record_router_correction,
    router_self_repair_dir,
    router_correction_response,
    turn_surface_decision_cls,
    intent_decision_cls,
    event_emitter,
):
    if router_correction is not None:
        correction_payload = record_router_correction(settings.state_dir, router_correction)
        repair_dir = router_self_repair_dir(settings.state_dir)
        content = router_correction_response(router_correction, repair_dir / "incidents.jsonl")
        return finalize_short_circuit_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            intent=intent_decision_cls(
                mode="chat",
                intent="router_self_repair_feedback",
                complexity="low",
                needs_knowledge=False,
                needs_execution=False,
                refined_query=router_correction.original_message,
                answer_model="direct",
                confidence=1.0,
            ),
            content=content,
            model="router_self_repair",
            action="router_self_repair_recorded",
            primary_lane="tool",
            detail_key="router_self_repair",
            detail_value=correction_payload,
            result_sections={"router_self_repair": correction_payload},
            surface_metadata={
                **turn_surface_decision_cls().to_metadata(),
                "routing_source": "router_self_repair_feedback",
            },
            event_emitter=event_emitter,
        )

    if (
        ("trang thai" in normalized_message or "status" in normalized_message or "readiness" in normalized_message)
        and any(
            marker in normalized_message
            for marker in (
                "office assistant",
                "desktop control",
                "connector",
                "connectors",
                "vision",
                "thi giac",
            )
        )
    ):
        live_demo = await asyncio.to_thread(get_dashboard_live_demo_payload)
        office = dict(live_demo.get("office") or {})
        desktop = dict(live_demo.get("desktop_control") or {})
        connectors = dict((live_demo.get("connectors") or {}).get("google_workspace") or {})
        vision = dict(desktop.get("vision_observer") or {})
        gui_broker = dict(desktop.get("gui_broker") or {})
        pending = dict(desktop.get("pending_confirmations") or {})
        content = (
            "Trang thai runtime live hien tai:\n"
            f"- Office Assistant: {office.get('status') or 'unknown'} | {office.get('detail') or ''}\n"
            f"- Desktop Control: {dict(desktop.get('browser_automation') or {}).get('status') or 'unknown'}"
            f" | gui_broker={gui_broker.get('status') or 'unknown'}"
            f" | desktop_session_attached={gui_broker.get('desktop_session_attached')}\n"
            f"- Connectors Google Workspace: {connectors.get('overall_status') or 'unknown'}\n"
            f"- Vision: {vision.get('status') or 'unknown'} | model={vision.get('model') or 'unknown'}\n"
            f"- Pending confirmations: {pending.get('count') or 0}"
        )
        return finalize_short_circuit_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            intent=intent_decision_cls(
                mode="chat",
                intent="runtime_status_live_demo",
                complexity="low",
                needs_knowledge=False,
                needs_execution=False,
                refined_query=message,
                answer_model="fast",
                confidence=1.0,
            ),
            content=content,
            model="runtime_status",
            action="runtime_status_live_demo",
            primary_lane="tool",
            detail_key="runtime_status",
            detail_value=live_demo,
            result_sections={"runtime_status": live_demo},
            surface_metadata=turn_surface_decision_cls().to_metadata(),
            event_emitter=event_emitter,
        )

    return None