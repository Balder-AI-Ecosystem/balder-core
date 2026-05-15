from __future__ import annotations

from typing import Any


async def dispatch_navigation_route(
    *,
    route,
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
    browser_context: dict[str, str],
    event_emitter,
    navigation_save_request,
    preferred_site_save_request,
    navigation_interaction_request_builder,
    parse_navigation_workflow_steps,
    build_current_page_read_request,
    build_target_read_request,
    is_concrete_navigation_read_request,
    build_search_tool_request_from_route,
    handle_navigation_save_turn,
    handle_preferred_site_save_turn,
    handle_navigation_workflow_turn,
    handle_navigation_interaction_turn,
    handle_navigation_read_turn,
    handle_search_turn,
):
    endpoint = route.endpoint

    if navigation_save_request is not None and endpoint in {"web.memory.save_destination", "web.read.target", "web.read.current_page"}:
        return await handle_navigation_save_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            navigation_memory=navigation_memory,
            navigation_save_request=navigation_save_request,
            event_emitter=event_emitter,
        )
    if preferred_site_save_request is not None:
        preferred_site_key = str(getattr(preferred_site_save_request, "site_key", "") or "").strip()
        preferred_site_target = str(getattr(preferred_site_save_request, "target", "") or "").strip()
        if preferred_site_key and preferred_site_target.startswith(("http://", "https://")):
            return await handle_preferred_site_save_turn(
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                history=history,
                kb=kb,
                memory_module=memory_module,
                navigation_memory=navigation_memory,
                preferred_site_save_request=preferred_site_save_request,
                event_emitter=event_emitter,
            )

    if endpoint == "web.memory.save_destination":
        if navigation_save_request is None:
            return None
        return await handle_navigation_save_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            navigation_memory=navigation_memory,
            navigation_save_request=navigation_save_request,
            event_emitter=event_emitter,
        )

    if endpoint == "web.memory.save_preferred_site":
        preferred_site_key = str(getattr(preferred_site_save_request, "site_key", "") or "").strip()
        preferred_site_target = str(getattr(preferred_site_save_request, "target", "") or "").strip()
        if not preferred_site_key or not preferred_site_target.startswith(("http://", "https://")):
            return None
        return await handle_preferred_site_save_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            navigation_memory=navigation_memory,
            preferred_site_save_request=preferred_site_save_request,
            event_emitter=event_emitter,
        )

    if endpoint in {"web.workflow.run", "web.interaction.perform", "web.read.current_page", "web.read.target"}:
        navigation_workflow_steps = parse_navigation_workflow_steps(message)
        if endpoint == "web.workflow.run" and navigation_workflow_steps is None:
            return None
        if navigation_workflow_steps is not None:
            return await handle_navigation_workflow_turn(
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                history=history,
                kb=kb,
                memory_module=memory_module,
                settings=settings,
                execution_module=execution_module,
                client=client,
                models=models,
                navigation_workflow_steps=navigation_workflow_steps,
                event_emitter=event_emitter,
            )

    if endpoint == "web.interaction.perform":
        navigation_interaction_request = navigation_interaction_request_builder(
            memory_module,
            navigation_memory,
            message,
            default_title=browser_context["title"],
            default_target=browser_context["target"] or None,
            default_open_strategy=browser_context["open_strategy"],
        )
        if navigation_interaction_request is None:
            return None
        return await handle_navigation_interaction_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            execution_module=execution_module,
            navigation_interaction_request=navigation_interaction_request,
            event_emitter=event_emitter,
        )

    if endpoint == "web.search.news":
        legacy_read_parser = getattr(memory_module, "parse_navigation_read_request", None)
        if legacy_read_parser is None:
            legacy_read_parser = lambda memory, value, **kwargs: memory.parse_read_request(value, **kwargs)
        navigation_read_request = legacy_read_parser(
            navigation_memory,
            message,
            default_title=browser_context["title"],
            default_target=browser_context["target"],
            default_open_strategy=browser_context["open_strategy"],
        )
        if is_concrete_navigation_read_request(navigation_read_request) and str(
            getattr(navigation_read_request, "target_mode", "") or getattr(navigation_read_request, "scope", "") or ""
        ).strip().lower() != "web_search":
            return await handle_navigation_read_turn(
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                history=history,
                kb=kb,
                memory_module=memory_module,
                execution_module=execution_module,
                client=client,
                models=models,
                navigation_read_request=navigation_read_request,
                format_model_error=format_model_error,
                event_emitter=event_emitter,
            )
        return await handle_search_turn(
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
            search_request=build_search_tool_request_from_route(route, message),
            event_emitter=event_emitter,
        )

    if endpoint in {"web.read.current_page", "web.read.target"}:
        navigation_read_request = (
            build_current_page_read_request(route, message, browser_context)
            if endpoint == "web.read.current_page"
            else build_target_read_request(route, message, browser_context, memory_module, navigation_memory)
        )
        if navigation_read_request is None:
            return None
        return await handle_navigation_read_turn(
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
        )

    return None