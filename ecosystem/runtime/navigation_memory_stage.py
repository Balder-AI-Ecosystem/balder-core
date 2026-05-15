from __future__ import annotations

from typing import Any

from ecosystem.kernel.intent import IntentDecision


async def handle_navigation_save_stage(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    navigation_memory,
    navigation_save_request,
    event_emitter,
    save_navigation_destination_with_skill_fallback,
    format_navigation_memory_response,
    finalize_short_circuit_turn,
    web_surface_metadata,
    trace_span,
) -> dict[str, Any]:
    emit_event = event_emitter
    with trace_span("navigation_memory", label="Navigation Memory"):
        emit_event(
            "progress",
            {
                "step": "NAVIGATION_MEMORY",
                "message": f"Saving navigation destination: {navigation_save_request.title}",
            },
        )
        navigation_save_result = await save_navigation_destination_with_skill_fallback(
            memory_module=memory_module,
            navigation_memory=navigation_memory,
            navigation_save_request=navigation_save_request,
            session_id=session_id,
        )
    content = format_navigation_memory_response(navigation_save_result)
    intent = IntentDecision(
        intent="save_navigation_destination",
        mode="chat",
        complexity="low",
        needs_knowledge=False,
        needs_execution=False,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    navigation_detail = {
        "operation": navigation_save_result.operation,
        "id": navigation_save_result.destination.id,
        "title": navigation_save_result.destination.title,
        "target": navigation_save_result.destination.target,
        "path": navigation_save_result.path,
    }
    return finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content=content,
        model="navigation_memory",
        action="save_navigation_destination",
        primary_lane="memory",
        detail_key="navigation_memory",
        detail_value=navigation_detail,
        result_sections={"navigation_memory": navigation_detail},
        surface_metadata=web_surface_metadata(message),
        event_emitter=event_emitter,
    )


async def handle_preferred_site_save_stage(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    navigation_memory,
    preferred_site_save_request,
    event_emitter,
    save_preferred_site_with_skill_fallback,
    finalize_short_circuit_turn,
    web_surface_metadata,
    trace_span,
) -> dict[str, Any]:
    emit_event = event_emitter
    with trace_span("navigation_memory", label="Preferred Site Memory"):
        emit_event(
            "progress",
            {
                "step": "NAVIGATION_MEMORY",
                "message": f"Saving preferred site: {preferred_site_save_request.site_key}",
            },
        )
        preferred_site_save_result = await save_preferred_site_with_skill_fallback(
            memory_module=memory_module,
            navigation_memory=navigation_memory,
            preferred_site_save_request=preferred_site_save_request,
            session_id=session_id,
        )
    operation = str(preferred_site_save_result.operation or "").strip().lower()
    site_key = str(preferred_site_save_result.site_key or "").strip()
    target = str(preferred_site_save_result.target or "").strip()
    if operation == "created":
        content = f"Da luu web uu tien cho `{site_key}` -> `{target}`."
    elif operation == "updated":
        content = f"Da cap nhat web uu tien cho `{site_key}` -> `{target}`."
    else:
        content = f"Web uu tien cho `{site_key}` da tro toi `{target}`."
    intent = IntentDecision(
        intent="save_preferred_site",
        mode="chat",
        complexity="low",
        needs_knowledge=False,
        needs_execution=False,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    preferred_site_detail = {
        "operation": preferred_site_save_result.operation,
        "site_key": site_key,
        "target": target,
        "path": preferred_site_save_result.path,
    }
    return finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content=content,
        model="navigation_memory",
        action="save_preferred_site",
        primary_lane="memory",
        detail_key="preferred_site",
        detail_value=preferred_site_detail,
        result_sections={"preferred_site": preferred_site_detail},
        surface_metadata=web_surface_metadata(message),
        event_emitter=event_emitter,
    )