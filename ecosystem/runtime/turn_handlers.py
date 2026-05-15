from __future__ import annotations

import asyncio
import re
from types import SimpleNamespace
from typing import Any
from urllib.parse import quote_plus

from ecosystem.kernel.execution_handoff import (
    execute_browser_fetch_async,
    execute_browser_session_tool_action_async,
    execute_memory_recall_async,
    execute_navigation_memory_skill_async,
)
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_span
from ecosystem.runtime.kernel_router import (
    _build_desktop_action_tool_request,
    _format_desktop_action_response,
)
from ecosystem.runtime.navigation_router import (
    _build_navigation_analysis_prompt,
    _build_navigation_browser_session_analysis_prompt,
    _build_navigation_browser_session_request,
    _build_navigation_interaction_request,
    _format_navigation_browser_session_response,
    _format_navigation_fetch_response,
    _format_navigation_interaction_response,
    _format_navigation_memory_response,
    _parse_navigation_workflow_steps,
    _run_navigation_read_step,
    _should_prefer_browser_session,
)
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.domains.office import OfficeAssistantModule
from ecosystem.runtime.browser_mission import BrowserMissionExecutor, BrowserMissionPlan
from ecosystem.runtime.navigation_action_stage import handle_navigation_interaction_stage, handle_navigation_workflow_stage
from ecosystem.runtime.navigation_dispatch_stage import dispatch_navigation_route
from ecosystem.runtime.navigation_memory_stage import handle_navigation_save_stage, handle_preferred_site_save_stage
from ecosystem.runtime.navigation_read_stage import handle_navigation_read_stage, handle_search_stage
from ecosystem.runtime.turn_handler_browser_helpers import (
    execute_external_web_research_skill as _execute_external_web_research_skill,
    execute_web_research_request_with_fallback as _execute_web_research_request_with_fallback_impl,
    extract_browser_lookup_mission_request as _extract_browser_lookup_mission_request,
    extract_browser_report_mission_request as _extract_browser_report_mission_request,
    handle_browser_report_mission_helper as _handle_browser_report_mission_turn_impl,
)
from ecosystem.runtime.turn_handler_news_helpers import (
    build_fast_news_digest as _build_fast_news_digest,
    pick_article_candidates as _pick_article_candidates,
    pick_article_url as _pick_article_url,
)
from ecosystem.runtime.turn_handler_memory_helpers import (
    recover_knowledge_with_skill_fallback as _recover_knowledge_with_skill_fallback_impl,
    save_navigation_destination_with_skill_fallback as _save_navigation_destination_with_skill_fallback_impl,
    save_preferred_site_with_skill_fallback as _save_preferred_site_with_skill_fallback_impl,
)
from ecosystem.runtime.turn_handler_surface_helpers import (
    build_capture_screen_request as _build_capture_screen_request,
    build_observe_page_request as _build_observe_page_request,
    build_ocr_image_request as _build_ocr_image_request,
    default_reasoning_advisory as _default_reasoning_advisory,
    default_reasoning_escalation as _default_reasoning_escalation,
    desktop_pending_action as _desktop_pending_action,
    finalize_short_circuit_turn as _finalize_short_circuit_turn,
)
from ecosystem.runtime.navigation_route_helpers import (
    build_crawler_tool_request as _build_crawler_tool_request,
    build_current_page_read_request as _build_current_page_read_request,
    build_extract_content_tool_request as _build_extract_content_tool_request,
    build_target_read_request as _build_target_read_request,
    is_concrete_navigation_read_request as _is_concrete_navigation_read_request,
    navigation_interaction_request as _navigation_interaction_request,
    navigation_read_request as _navigation_read_request,
    navigation_save_request as _navigation_save_request,
    preferred_site_save_request as _preferred_site_save_request,
    web_route_from_envelope as _web_route_from_envelope,
)
from ecosystem.runtime.navigation_web_helpers import (
    build_search_tool_request,
    build_search_tool_request_from_route,
    current_browser_context,
    looks_like_web_search_request,
    navigation_temporal_detail,
    search_candidate_urls,
    search_tokens,
    web_surface_metadata,
)
from ecosystem.runtime.web_route_stage import resolve_web_route, resolve_web_route_with_compat_fallback
from ecosystem.runtime.web_route_contract import WebRouteEnvelope, plan_web_route

_current_browser_context = current_browser_context
_navigation_temporal_detail = navigation_temporal_detail
_web_surface_metadata = web_surface_metadata
_looks_like_web_search_request = looks_like_web_search_request
_search_tokens = search_tokens
_search_candidate_urls = search_candidate_urls
_build_search_tool_request = build_search_tool_request
_build_search_tool_request_from_route = build_search_tool_request_from_route


async def _recover_knowledge_with_skill_fallback(
    *,
    kb,
    memory_module,
    query: str,
    session_id: str | None = None,
    top_k: int | None = None,
    profile_id: str | None = None,
) -> dict[str, Any]:
    recovery = await execute_memory_recall_async(
        query,
        kb=kb,
        top_k=top_k,
        profile_id=profile_id,
        session_id=session_id,
    )
    if recovery is not None:
        return recovery
    return await memory_module.recover_knowledge(kb, query, top_k=top_k, profile_id=profile_id)


async def _save_navigation_destination_with_skill_fallback(
    *,
    memory_module,
    navigation_memory,
    navigation_save_request,
    session_id: str | None = None,
):
    payload = await execute_navigation_memory_skill_async(
        operation="save_navigation_destination",
        parameters={
            "title": navigation_save_request.title,
            "target": navigation_save_request.target,
            "aliases": list(navigation_save_request.aliases),
            "type": navigation_save_request.type,
            "open_strategy": navigation_save_request.open_strategy,
        },
        session_id=session_id,
    )
    if payload is not None:
        detail = dict(payload.get("navigation_memory") or {})
        destination = SimpleNamespace(**dict(detail.get("destination") or {}))
        return SimpleNamespace(
            operation=str(detail.get("operation") or "").strip(),
            destination=destination,
            path=str(detail.get("path") or "").strip(),
        )
    return await asyncio.to_thread(
        memory_module.upsert_navigation_destination,
        navigation_memory=navigation_memory,
        request=navigation_save_request,
    )


async def _save_preferred_site_with_skill_fallback(
    *,
    memory_module,
    navigation_memory,
    preferred_site_save_request,
    session_id: str | None = None,
):
    payload = await execute_navigation_memory_skill_async(
        operation="save_preferred_site",
        parameters={
            "site_key": preferred_site_save_request.site_key,
            "target": preferred_site_save_request.target,
            "label": getattr(preferred_site_save_request, "label", ""),
        },
        session_id=session_id,
    )
    if payload is not None:
        detail = dict(payload.get("preferred_site") or {})
        return SimpleNamespace(
            operation=str(detail.get("operation") or "").strip(),
            site_key=str(detail.get("site_key") or "").strip(),
            target=str(detail.get("target") or "").strip(),
            path=str(detail.get("path") or "").strip(),
        )
    return await asyncio.to_thread(
        memory_module.upsert_preferred_site,
        navigation_memory=navigation_memory,
        request=preferred_site_save_request,
    )


async def _handle_browser_report_mission_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    mission_request: dict[str, Any],
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await _handle_browser_report_mission_turn_impl(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        execution_module=execution_module,
        mission_request=mission_request,
        office_assistant_module_cls=OfficeAssistantModule,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        event_emitter=event_emitter,
    )


async def _execute_web_research_request_with_fallback(
    *,
    request: ToolActionRequest,
    session_id: str | None,
    execution_module,
) -> dict[str, Any]:
    return await _execute_web_research_request_with_fallback_impl(
        request=request,
        session_id=session_id,
        execution_module=execution_module,
        execute_external_skill=_execute_external_web_research_skill,
    )


async def _handle_navigation_save_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    navigation_memory,
    navigation_save_request,
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await handle_navigation_save_stage(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        navigation_memory=navigation_memory,
        navigation_save_request=navigation_save_request,
        event_emitter=event_emitter,
        save_navigation_destination_with_skill_fallback=_save_navigation_destination_with_skill_fallback,
        format_navigation_memory_response=_format_navigation_memory_response,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        trace_span=trace_span,
    )


async def _handle_preferred_site_save_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    navigation_memory,
    preferred_site_save_request,
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await handle_preferred_site_save_stage(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        navigation_memory=navigation_memory,
        preferred_site_save_request=preferred_site_save_request,
        event_emitter=event_emitter,
        save_preferred_site_with_skill_fallback=_save_preferred_site_with_skill_fallback,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        trace_span=trace_span,
    )


async def _handle_navigation_workflow_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    settings,
    execution_module,
    client,
    models: dict[str, str],
    navigation_workflow_steps: list[dict[str, Any]],
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await handle_navigation_workflow_stage(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        execution_module=execution_module,
        client=client,
        models=models,
        navigation_workflow_steps=navigation_workflow_steps,
        event_emitter=event_emitter,
        build_desktop_action_tool_request=_build_desktop_action_tool_request,
        format_desktop_action_response=_format_desktop_action_response,
        execute_browser_session_tool_action_async=execute_browser_session_tool_action_async,
        build_navigation_interaction_request=_build_navigation_interaction_request,
        format_navigation_interaction_response=_format_navigation_interaction_response,
        run_navigation_read_step=_run_navigation_read_step,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        trace_span=trace_span,
    )


async def _handle_navigation_interaction_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    navigation_interaction_request,
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await handle_navigation_interaction_stage(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        execution_module=execution_module,
        navigation_interaction_request=navigation_interaction_request,
        event_emitter=event_emitter,
        execute_browser_session_tool_action_async=execute_browser_session_tool_action_async,
        build_navigation_interaction_request=_build_navigation_interaction_request,
        format_navigation_interaction_response=_format_navigation_interaction_response,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        trace_span=trace_span,
    )


async def _handle_navigation_read_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    client,
    models: dict[str, str],
    format_model_error,
    navigation_read_request,
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await handle_navigation_read_stage(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        execution_module=execution_module,
        client=client,
        models=models,
        format_model_error=format_model_error,
        navigation_read_request=navigation_read_request,
        event_emitter=event_emitter,
        should_prefer_browser_session=_should_prefer_browser_session,
        execute_browser_fetch_async=execute_browser_fetch_async,
        execute_browser_session_tool_action_async=execute_browser_session_tool_action_async,
        build_navigation_browser_session_request=_build_navigation_browser_session_request,
        format_navigation_browser_session_response=_format_navigation_browser_session_response,
        format_navigation_fetch_response=_format_navigation_fetch_response,
        build_navigation_browser_session_analysis_prompt=_build_navigation_browser_session_analysis_prompt,
        build_navigation_analysis_prompt=_build_navigation_analysis_prompt,
        navigation_temporal_detail=_navigation_temporal_detail,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        trace_span=trace_span,
    )


async def try_handle_navigation_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    settings,
    memory_module,
    execution_module,
    client,
    models: dict[str, str],
    kb,
    history,
    navigation_memory,
    format_model_error,
    route_envelope: dict[str, Any] | None = None,
    allow_route_replanning: bool = True,
    event_emitter=emit_event,
) -> dict[str, Any] | None:
    mission_request = _extract_browser_report_mission_request(message)
    if mission_request is not None:
        return await _handle_browser_report_mission_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            execution_module=execution_module,
            mission_request=mission_request,
            event_emitter=event_emitter,
        )
    lookup_request = _extract_browser_lookup_mission_request(message)
    if lookup_request is not None:
        return await _handle_browser_report_mission_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            execution_module=execution_module,
            mission_request=lookup_request,
            event_emitter=event_emitter,
        )
    browser_context = _current_browser_context(settings)
    route = await resolve_web_route(
        route_envelope=route_envelope,
        models=models,
        web_route_from_envelope=_web_route_from_envelope,
    )
    if route is None and allow_route_replanning:
        route = await resolve_web_route_with_compat_fallback(
            message=message,
            route_envelope=route_envelope,
            models=models,
            browser_context=browser_context,
            memory_module=memory_module,
            navigation_memory=navigation_memory,
            client=client,
            web_route_from_envelope=_web_route_from_envelope,
            plan_web_route=plan_web_route,
        )
    if route is None:
        return None
    navigation_save_request = _navigation_save_request(memory_module, navigation_memory, message)
    preferred_site_save_request = _preferred_site_save_request(memory_module, navigation_memory, message)

    workflow_clause_parser = getattr(memory_module, "parse_navigation_workflow_clauses", None)
    if workflow_clause_parser is None:
        workflow_clause_parser = lambda memory, value: memory.parse_workflow_clauses(value)
    interaction_parser = getattr(memory_module, "parse_navigation_interaction_request", None)
    if interaction_parser is None:
        interaction_parser = lambda memory, value, **kwargs: memory.parse_interaction_request(value, **kwargs)
    read_parser = getattr(memory_module, "parse_navigation_read_request", None)
    if read_parser is None:
        read_parser = lambda memory, value, **kwargs: memory.parse_read_request(value, **kwargs)

    return await dispatch_navigation_route(
        route=route,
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
        browser_context=browser_context,
        event_emitter=event_emitter,
        navigation_save_request=navigation_save_request,
        preferred_site_save_request=preferred_site_save_request,
        navigation_interaction_request_builder=_navigation_interaction_request,
        parse_navigation_workflow_steps=lambda current_message: _parse_navigation_workflow_steps(
            current_message,
            navigation_memory,
            settings=settings,
            workflow_clause_parser=workflow_clause_parser,
            interaction_parser=interaction_parser,
            read_parser=read_parser,
        ),
        build_current_page_read_request=_build_current_page_read_request,
        build_target_read_request=_build_target_read_request,
        is_concrete_navigation_read_request=_is_concrete_navigation_read_request,
        build_search_tool_request_from_route=_build_search_tool_request_from_route,
        handle_navigation_save_turn=_handle_navigation_save_turn,
        handle_preferred_site_save_turn=_handle_preferred_site_save_turn,
        handle_navigation_workflow_turn=_handle_navigation_workflow_turn,
        handle_navigation_interaction_turn=_handle_navigation_interaction_turn,
        handle_navigation_read_turn=_handle_navigation_read_turn,
        handle_search_turn=_handle_search_turn,
    )


async def _handle_search_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    client,
    models: dict[str, str],
    format_model_error,
    search_request: ToolActionRequest | None = None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    return await handle_search_stage(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        execution_module=execution_module,
        client=client,
        models=models,
        format_model_error=format_model_error,
        search_request=search_request,
        event_emitter=event_emitter,
        build_search_tool_request=_build_search_tool_request,
        execute_web_research_request_with_fallback=_execute_web_research_request_with_fallback,
        search_candidate_urls=_search_candidate_urls,
        build_crawler_tool_request=_build_crawler_tool_request,
        pick_article_candidates=_pick_article_candidates,
        build_extract_content_tool_request=_build_extract_content_tool_request,
        build_fast_news_digest=_build_fast_news_digest,
        finalize_short_circuit_turn=_finalize_short_circuit_turn,
        web_surface_metadata=_web_surface_metadata,
        trace_span=trace_span,
    )


