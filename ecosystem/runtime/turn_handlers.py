from __future__ import annotations

import asyncio
from typing import Any

from ecosystem.cognition.intent import IntentDecision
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
    _build_navigation_fetch_request,
    _build_navigation_interaction_request,
    _format_navigation_browser_session_response,
    _format_navigation_fetch_response,
    _format_navigation_interaction_response,
    _format_navigation_memory_response,
    _parse_navigation_workflow_steps,
    _run_navigation_read_step,
    _should_prefer_browser_session,
)


def _default_reasoning_escalation() -> dict[str, Any]:
    return {
        "should_escalate": False,
        "reason": "not_needed",
        "priority": "low",
        "target_role": "planner_reasoner",
        "advisory_only": True,
    }


def _default_reasoning_advisory() -> dict[str, Any]:
    return {
        "used": False,
        "latency_ms": 0,
        "error": None,
        "advisory": None,
        "model": None,
    }


def _desktop_pending_action(desktop_plan, desktop_tool_result: dict[str, Any] | None) -> dict[str, Any] | None:
    if not getattr(desktop_plan, "matched", False):
        return None
    payload = dict(desktop_tool_result or {})
    if str(payload.get("status") or "").strip() != "awaiting_confirmation":
        return None
    confirmation_token = str(payload.get("confirmation_token") or "").strip()
    if not confirmation_token:
        return None
    preview = dict(payload.get("preview") or {})
    parameters = dict(getattr(desktop_plan, "parameters", {}) or {})
    expected_process_id = int(preview.get("expected_process_id") or 0)
    expected_window_handle = str(preview.get("expected_window_handle") or "").strip()
    preview_window_title = str(preview.get("window_title") or "").strip()
    if expected_process_id and not int(parameters.get("expected_process_id") or 0):
        parameters["expected_process_id"] = expected_process_id
    if expected_window_handle and not str(parameters.get("expected_window_handle") or "").strip():
        parameters["expected_window_handle"] = expected_window_handle
    if preview_window_title and not str(parameters.get("window_title") or "").strip():
        parameters["window_title"] = preview_window_title
    return {
        "control_mode": "desktop",
        "action": "desktop_tool_confirmation",
        "status": "pending",
        "summary": str(getattr(desktop_plan, "summary", "") or "").strip(),
        "intent": str(getattr(desktop_plan, "intent", "") or "").strip(),
        "subject": str(getattr(desktop_plan, "subject", "") or "").strip(),
        "adapter_name": str(getattr(desktop_plan, "adapter_name", "") or "").strip(),
        "tool_action": str(getattr(desktop_plan, "action", "") or "").strip(),
        "target": getattr(desktop_plan, "target", None),
        "parameters": parameters,
        "canonical_target": str(getattr(desktop_plan, "canonical_target", "") or "").strip(),
        "confirmation_token": confirmation_token,
        "preview": preview,
    }


def _finalize_short_circuit_turn(
    *,
    history,
    kb,
    memory_module,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    intent: IntentDecision,
    content: str,
    model: str,
    action: str,
    primary_lane: str,
    detail_key: str,
    detail_value: dict[str, Any],
    result_sections: dict[str, Any],
    execution_failure_reason: str | None = None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    reasoning_escalation = _default_reasoning_escalation()
    reasoning_advisory = _default_reasoning_advisory()
    grounding_contract = memory_module.assess_grounding(kb, [], primary_lane=primary_lane)
    assistant_meta = {
        "mode": intent.mode,
        "intent": intent.intent,
        "control_mode": "chat",
        "action": action,
        "reasoning_would_escalate": False,
        "reasoning_escalation_reason": "not_needed",
        "reasoning_target_role": "planner_reasoner",
        "reasoning_advisory_used": False,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        detail_key: detail_value,
    }
    memory_module.save_history_message(history, "assistant", content, meta=assistant_meta)
    result = {
        "content": content,
        "model": model,
        "mode": intent.mode,
        "control_mode": "chat",
        "action": action,
        "intent": intent.intent,
        "complexity": intent.complexity,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "pending_action": None,
        "desktop_action": None,
        "self_query_type": None,
        "reasoning_escalation": reasoning_escalation,
        "reasoning_advisory": reasoning_advisory,
        "grounding": grounding_contract,
        "knowledge_hits": [],
    }
    result.update(result_sections)
    emit_event(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "control_mode": "chat",
            "action": action,
            "intent": intent.intent,
            "model": model,
            "session_id": session_id or "default",
            "turn_note_last_mode": turn_note.get("last_mode"),
            "turn_note_open_loop": turn_note.get("open_loop"),
            "knowledge_hits": 0,
            "self_query_type": None,
            "reasoning_would_escalate": False,
            "reasoning_escalation_reason": "not_needed",
            "reasoning_target_role": "planner_reasoner",
            "reasoning_latency_ms": 0,
            "reasoning_advisory_used": False,
            "reasoning_model": None,
            "reasoning_error": None,
            "intent_confidence_score": intent.confidence,
            "knowledge_conflict_score": memory_module.knowledge_conflict_score(kb),
            "answer_confidence_mode": grounding_contract.get("mode"),
            "answer_confidence_score": grounding_contract.get("confidence"),
            "execution_failure_reason": execution_failure_reason,
        },
    )
    return result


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
    emit_event = event_emitter
    with trace_span("navigation_memory", label="Navigation Memory"):
        emit_event(
            "progress",
            {
                "step": "NAVIGATION_MEMORY",
                "message": f"Saving navigation destination: {navigation_save_request.title}",
            },
        )
        navigation_save_result = await asyncio.to_thread(
            memory_module.upsert_navigation_destination,
            navigation_memory,
            navigation_save_request,
        )
    content = _format_navigation_memory_response(navigation_save_result)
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
    return _finalize_short_circuit_turn(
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
        event_emitter=event_emitter,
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
    emit_event = event_emitter
    workflow_step_records: list[dict[str, Any]] = []
    workflow_lines: list[str] = []
    completed_steps = 0
    stopped_at_step: int | None = None
    overall_status = "completed"
    with trace_span("navigation_workflow", label="Navigation Workflow"):
        for index, step in enumerate(navigation_workflow_steps, start=1):
            emit_event(
                "progress",
                {
                    "step": "NAVIGATION_WORKFLOW",
                    "message": f"Workflow step {index}/{len(navigation_workflow_steps)}: {step['clause']}",
                },
            )
            if step["kind"] == "desktop":
                desktop_plan = step["plan"]
                desktop_request = _build_desktop_action_tool_request(desktop_plan)
                desktop_tool_result = (
                    await execution_module.execute_tool_action_async(desktop_request)
                    if desktop_request is not None
                    else {"status": "blocked", "detail": "Desktop action request could not be built.", "output": {}}
                )
                step_content = _format_desktop_action_response(desktop_plan, desktop_tool_result)
                step_status = str(desktop_tool_result.get("status") or "failed")
                workflow_step_records.append(
                    {
                        "index": index,
                        "kind": "desktop",
                        "clause": step["clause"],
                        "status": step_status,
                        "intent": desktop_plan.intent,
                        "target": desktop_plan.canonical_target or desktop_plan.target,
                        "content": step_content,
                    }
                )
            elif step["kind"] == "interaction":
                interaction_request = step["request"]
                interaction_tool_result = await execution_module.execute_tool_action_async(
                    _build_navigation_interaction_request(interaction_request),
                )
                step_content = _format_navigation_interaction_response(interaction_request, interaction_tool_result)
                step_status = str(interaction_tool_result.get("status") or "failed")
                post_action = (((interaction_tool_result.get("output") or {}).get("evidence") or {}).get("post_action") or {})
                workflow_step_records.append(
                    {
                        "index": index,
                        "kind": "interaction",
                        "clause": step["clause"],
                        "status": step_status,
                        "operation": interaction_request.operation,
                        "label": interaction_request.label,
                        "target": interaction_request.target,
                        "post_action_observed": bool(post_action.get("observed")),
                        "ui_changed": bool(post_action.get("ui_changed")),
                        "content": step_content,
                    }
                )
            else:
                read_request = step["request"]
                read_result = await _run_navigation_read_step(
                    read_request,
                    tool_manager=execution_module.tool_manager,
                    client=client,
                    models=models,
                )
                step_content = str(read_result.get("content") or "").strip()
                step_status = str(read_result.get("status") or "failed")
                workflow_step_records.append(
                    {
                        "index": index,
                        "kind": "read",
                        "clause": step["clause"],
                        "status": step_status,
                        "operation": read_request.operation,
                        "title": read_request.title,
                        "target": read_request.target,
                        "browser_session_used": bool(read_result.get("browser_session_used")),
                        "content": step_content,
                    }
                )
            workflow_lines.append(f"{index}. {step_content}")
            if step_status == "completed":
                completed_steps = index
                continue
            overall_status = step_status or "failed"
            stopped_at_step = index
            break
    content = "Workflow da duoc xu ly:\n" + "\n".join(workflow_lines)
    if stopped_at_step is not None:
        content += f"\nWorkflow dung tai buoc {stopped_at_step}."
    intent = IntentDecision(
        intent="navigation_workflow",
        mode="chat",
        complexity="medium",
        needs_knowledge=False,
        needs_execution=True,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    workflow_detail = {
        "step_count": len(navigation_workflow_steps),
        "completed_steps": completed_steps,
        "stopped_at_step": stopped_at_step,
        "status": overall_status,
        "steps": workflow_step_records,
    }
    return _finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content=content,
        model="navigation_workflow",
        action="navigation_workflow",
        primary_lane="tool",
        detail_key="navigation_workflow",
        detail_value=workflow_detail,
        result_sections={
            "navigation_memory": None,
            "navigation_read": None,
            "navigation_interaction": None,
            "navigation_workflow": workflow_detail,
        },
        execution_failure_reason=None if overall_status == "completed" else overall_status,
        event_emitter=event_emitter,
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
    emit_event = event_emitter
    with trace_span("navigation_interaction", label="Navigation Interaction"):
        emit_event(
            "progress",
            {
                "step": "NAVIGATION_INTERACTION",
                "message": (
                    f"Executing navigation interaction: "
                    f"{navigation_interaction_request.operation} {navigation_interaction_request.label}"
                ),
            },
        )
        navigation_interaction_result = await execution_module.execute_tool_action_async(
            _build_navigation_interaction_request(navigation_interaction_request),
        )
    content = _format_navigation_interaction_response(
        navigation_interaction_request,
        navigation_interaction_result,
    )
    intent = IntentDecision(
        intent=f"{navigation_interaction_request.operation}_navigation_destination",
        mode="chat",
        complexity="low",
        needs_knowledge=False,
        needs_execution=True,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    post_action = (((navigation_interaction_result.get("output") or {}).get("evidence") or {}).get("post_action") or {})
    navigation_detail = {
        "operation": navigation_interaction_request.operation,
        "label": navigation_interaction_request.label,
        "value": getattr(navigation_interaction_request, "value", ""),
        "title": getattr(navigation_interaction_request, "title", ""),
        "target": getattr(navigation_interaction_request, "target", None),
        "tool_status": navigation_interaction_result.get("status"),
        "post_action_observed": bool(post_action.get("observed")),
        "ui_changed": bool(post_action.get("ui_changed")),
    }
    return _finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content=content,
        model="browser_session",
        action="interact_navigation_destination",
        primary_lane="tool",
        detail_key="navigation_interaction",
        detail_value=navigation_detail,
        result_sections={
            "navigation_memory": None,
            "navigation_read": None,
            "navigation_interaction": navigation_detail,
        },
        event_emitter=event_emitter,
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
    emit_event = event_emitter
    navigation_tool_result: dict[str, Any] | None = None
    browser_session_result: dict[str, Any] | None = None
    prefer_browser_session = _should_prefer_browser_session(navigation_read_request)

    if prefer_browser_session:
        with trace_span("navigation_browser_session", label="Navigation Browser Session"):
            emit_event(
                "progress",
                {
                    "step": "NAVIGATION_BROWSER_SESSION",
                    "message": f"Observing navigation target in browser session: {navigation_read_request.title}",
                },
            )
            browser_session_result = await execution_module.execute_tool_action_async(
                _build_navigation_browser_session_request(navigation_read_request),
            )
        if str(browser_session_result.get("status") or "").strip() != "completed":
            with trace_span("navigation_fetch", label="Navigation Fetch"):
                emit_event(
                    "progress",
                    {
                        "step": "NAVIGATION_FETCH",
                        "message": f"Browser session failed for {navigation_read_request.title}; trying fetch.",
                    },
                )
                navigation_tool_result = await execution_module.execute_tool_action_async(
                    _build_navigation_fetch_request(navigation_read_request),
                )
    else:
        with trace_span("navigation_fetch", label="Navigation Fetch"):
            emit_event(
                "progress",
                {
                    "step": "NAVIGATION_FETCH",
                    "message": f"Fetching navigation target: {navigation_read_request.title}",
                },
            )
            navigation_tool_result = await execution_module.execute_tool_action_async(
                _build_navigation_fetch_request(navigation_read_request),
            )
        if str(navigation_tool_result.get("status") or "").strip() != "completed":
            with trace_span("navigation_browser_session", label="Navigation Browser Session"):
                emit_event(
                    "progress",
                    {
                        "step": "NAVIGATION_BROWSER_SESSION",
                        "message": f"Fetch failed for {navigation_read_request.title}; trying browser session.",
                    },
                )
                browser_session_result = await execution_module.execute_tool_action_async(
                    _build_navigation_browser_session_request(navigation_read_request),
                )

    model = "browser_fetch"
    active_read_result: dict[str, Any] | None = None
    active_read_lane = "web_browser"
    if browser_session_result is not None and str(browser_session_result.get("status") or "").strip() == "completed":
        active_read_result = browser_session_result
        active_read_lane = "browser_session"
        model = "browser_session"
    elif navigation_tool_result is not None and str(navigation_tool_result.get("status") or "").strip() == "completed":
        active_read_result = navigation_tool_result
        active_read_lane = "web_browser"
        model = "browser_fetch"

    if active_read_result is None:
        if browser_session_result is not None:
            content = _format_navigation_browser_session_response(navigation_read_request, browser_session_result)
            model = "browser_session"
        else:
            content = _format_navigation_fetch_response(navigation_read_request, navigation_tool_result or {})
            model = "browser_fetch"
    elif navigation_read_request.operation == "read":
        if active_read_lane == "browser_session":
            content = _format_navigation_browser_session_response(navigation_read_request, active_read_result)
            model = str((((active_read_result.get("output") or {}).get("evidence") or {}).get("model")) or "browser_session")
        else:
            content = _format_navigation_fetch_response(navigation_read_request, active_read_result)
    else:
        if active_read_lane == "browser_session":
            analysis_prompt = _build_navigation_browser_session_analysis_prompt(
                navigation_read_request,
                active_read_result,
            )
        else:
            analysis_prompt = _build_navigation_analysis_prompt(navigation_read_request, active_read_result)
        model = models["reasoning"] if navigation_read_request.operation == "analyze" else models["fast"]
        try:
            with trace_span("reasoning", label="Reasoning / Response"):
                emit_event(
                    "progress",
                    {
                        "step": "REASONING",
                        "message": f"Analyzing navigation content using {model}...",
                    },
                )
                content = await client.generate(
                    analysis_prompt,
                    model=model,
                    system_prompt=(
                        "Ban la JARVIS. Tra loi bang tieng Viet ro rang, ngan gon, "
                        "dua tren noi dung web da duoc quan sat hoac trich xuat san."
                    ),
                    temperature=0.2,
                    timeout=client.settings.ollama_generation_timeout,
                )
        except Exception as exc:
            content = (
                _format_navigation_browser_session_response(navigation_read_request, active_read_result)
                if active_read_lane == "browser_session"
                else _format_navigation_fetch_response(navigation_read_request, active_read_result)
            )
            emit_event("error", {"message": format_model_error(exc)})
            model = "browser_session" if active_read_lane == "browser_session" else "browser_fetch"

    intent = IntentDecision(
        intent=f"{navigation_read_request.operation}_navigation_destination",
        mode="chat",
        complexity="low",
        needs_knowledge=False,
        needs_execution=False,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    navigation_detail = {
        "operation": navigation_read_request.operation,
        "title": navigation_read_request.title,
        "target": navigation_read_request.target,
        "open_strategy": getattr(navigation_read_request, "open_strategy", "web_browser"),
        "tool_status": (navigation_tool_result or {}).get("status"),
        "browser_session_status": (browser_session_result or {}).get("status"),
        "browser_session_used": active_read_lane == "browser_session",
        "visual_fallback_used": browser_session_result is not None and not prefer_browser_session,
    }
    return _finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content=content,
        model=model,
        action="read_navigation_destination",
        primary_lane="tool",
        detail_key="navigation_read",
        detail_value=navigation_detail,
        result_sections={
            "navigation_memory": None,
            "navigation_read": navigation_detail,
        },
        event_emitter=event_emitter,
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
    event_emitter=emit_event,
) -> dict[str, Any] | None:
    navigation_save_request = memory_module.parse_navigation_save_request(navigation_memory, message)
    if navigation_save_request is not None:
        return await _handle_navigation_save_turn(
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

    navigation_workflow_steps = _parse_navigation_workflow_steps(
        message,
        navigation_memory,
        settings=settings,
        workflow_clause_parser=memory_module.parse_navigation_workflow_clauses,
        interaction_parser=memory_module.parse_navigation_interaction_request,
        read_parser=memory_module.parse_navigation_read_request,
    )
    if navigation_workflow_steps is not None:
        return await _handle_navigation_workflow_turn(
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

    navigation_interaction_request = memory_module.parse_navigation_interaction_request(navigation_memory, message)
    if navigation_interaction_request is not None:
        return await _handle_navigation_interaction_turn(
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

    navigation_read_request = memory_module.parse_navigation_read_request(navigation_memory, message)
    if navigation_read_request is not None:
        return await _handle_navigation_read_turn(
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


def handle_desktop_action_response(
    *,
    desktop_plan,
    desktop_tool_result,
    kb,
    memory_module,
    self_query_claim: str | None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    with trace_span("desktop_action", label="Desktop Action Response"):
        emit_event(
            "progress",
            {
                "step": "DESKTOP_ACTION",
                "message": "Returning desktop action result.",
            },
        )
    return {
        "content": _format_desktop_action_response(desktop_plan, desktop_tool_result or {"status": "blocked"}),
        "model": "desktop_action",
        "knowledge_hits": [],
        "context": "",
        "grounding_contract": memory_module.assess_grounding(
            kb,
            [],
            primary_lane="tool",
            self_query_claim=self_query_claim,
        ),
    }


def handle_direct_self_response(
    *,
    content: str,
    kb,
    memory_module,
    self_query_claim: str | None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    with trace_span("self_model", label="Self Model Direct Response"):
        emit_event(
            "progress",
            {
                "step": "SELF_MODEL",
                "message": "Returning direct response from self-model evidence.",
            },
        )
    with trace_span("reasoning", label="Reasoning / Response"):
        emit_event(
            "progress",
            {
                "step": "REASONING",
                "message": "Composing response from direct self-model evidence.",
            },
        )
    return {
        "content": content,
        "model": "self_model_direct",
        "knowledge_hits": [],
        "context": "",
        "grounding_contract": memory_module.assess_grounding(
            kb,
            [],
            primary_lane="self",
            self_query_claim=self_query_claim,
        ),
    }


def handle_control_gate_response(
    *,
    control: dict[str, Any],
    reasoning_advisory: dict[str, Any],
    kb,
    memory_module,
    self_query_claim: str | None,
    append_gate_advisory,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    with trace_span("gate", label="Control Gate"):
        emit_event(
            "progress",
            {
                "step": "GATE",
                "message": f"Turn held at {control['control_mode']}::{control['action']}.",
            },
        )
        content = append_gate_advisory(str(control["response_override"]), reasoning_advisory)
    with trace_span("reasoning", label="Reasoning / Response"):
        emit_event(
            "progress",
            {
                "step": "REASONING",
                "message": "Composing response from control gate decision.",
            },
        )
    return {
        "content": content,
        "model": "control_gate",
        "knowledge_hits": [],
        "context": "",
        "grounding_contract": memory_module.assess_grounding(
            kb,
            [],
            primary_lane="control",
            self_query_claim=self_query_claim,
        ),
    }


async def handle_lab_execution_branch(
    *,
    control: dict[str, Any],
    message: str,
    retrieval_query: str,
    recent_context: str,
    intent,
    kb,
    memory_module,
    self_query,
    graph_context: str,
    client,
    models: dict[str, str],
    merge_context,
    execution_module,
    run_lab_loop,
    format_model_error,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    execution_query = str(control.get("execution_query") or retrieval_query or message).strip()
    if intent.needs_knowledge:
        with trace_span("recovery", label="Knowledge Recovery"):
            emit_event("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {execution_query}"})
            recovery = await memory_module.recover_knowledge(kb, execution_query)
            lab_context = recovery["context"]
            knowledge_hits = recovery["hits"]
            emit_event("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
    else:
        lab_context = ""
        knowledge_hits = []

    grounding_contract = memory_module.assess_grounding(
        kb,
        knowledge_hits,
        primary_lane=memory_module.primary_lane(kb),
        self_query_claim=self_query.claim_label if self_query.activated else None,
        graph_inference=bool(graph_context.strip()),
    )

    combined_context = merge_context(
        recent_context,
        lab_context,
        self_query.context if self_query.activated else "",
        graph_context,
    )

    model = models["reasoning"]
    try:
        content = await execution_module.run_lab_goal(
            execution_query,
            client=client,
            context=combined_context,
            runner=run_lab_loop,
        )
    except Exception as exc:
        content = format_model_error(exc)
        emit_event("error", {"message": content})

    return {
        "content": content,
        "model": model,
        "knowledge_hits": knowledge_hits,
        "grounding_contract": grounding_contract,
    }


async def handle_general_answer_branch(
    *,
    message: str,
    retrieval_query: str,
    generation_message: str,
    raw_prior_context: str,
    graph_context: str,
    self_understanding_context: str,
    reasoning_advisory: dict[str, Any],
    intent,
    kb,
    memory_module,
    self_query,
    client,
    models: dict[str, str],
    looks_like_live_news_query,
    build_unverified_news_response,
    pick_chat_response_model,
    build_system_prompt,
    merge_self_context,
    format_grounding_contract,
    merge_reasoning_advisory,
    format_model_error,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    if intent.needs_knowledge:
        with trace_span("recovery", label="Knowledge Recovery"):
            emit_event("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {retrieval_query}"})
            recovery = await memory_module.recover_knowledge(kb, retrieval_query)
            context = recovery["context"]
            knowledge_hits = recovery["hits"]
            emit_event("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
    else:
        context = ""
        knowledge_hits = []

    grounding_contract = memory_module.assess_grounding(
        kb,
        knowledge_hits,
        primary_lane=memory_module.primary_lane(kb),
        self_query_claim=self_query.claim_label if self_query.activated else None,
        graph_inference=bool(graph_context.strip() and intent.mode in {"plan", "causal", "research"}),
    )

    if (
        intent.mode == "research"
        and intent.needs_knowledge
        and looks_like_live_news_query(retrieval_query or message, intent)
        and not knowledge_hits
    ):
        with trace_span("reasoning", label="Reasoning / Response"):
            emit_event(
                "progress",
                {
                    "step": "REASONING",
                    "message": "Applying grounding guard for unverified live-news request.",
                },
            )
            content = build_unverified_news_response(retrieval_query)
        model = "grounding_guard"
    else:
        model = pick_chat_response_model(
            message=message,
            intent=intent,
            self_query=self_query,
            prior_context=raw_prior_context,
            models=models,
        )

        system_prompt = build_system_prompt(
            intent.mode,
            context,
            graph_context,
            merge_self_context(
                self_query.context if self_query.activated else "",
                self_understanding_context,
            ),
            format_grounding_contract(grounding_contract),
        )
        system_prompt = merge_reasoning_advisory(system_prompt, reasoning_advisory)
        try:
            with trace_span("reasoning", label="Reasoning / Response"):
                emit_event("progress", {"step": "REASONING", "message": f"Generating response using {model}..."})
                content = await client.generate(
                    generation_message,
                    model=model,
                    system_prompt=system_prompt,
                    temperature=0.2,
                    timeout=client.settings.ollama_generation_timeout,
                )
        except Exception as exc:
            content = format_model_error(exc)
            emit_event("error", {"message": content})

    return {
        "content": content,
        "model": model,
        "knowledge_hits": knowledge_hits,
        "context": context,
        "grounding_contract": grounding_contract,
    }


def finalize_kernel_turn(
    *,
    history,
    memory_module,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    intent,
    control: dict[str, Any],
    content: str,
    model: str,
    desktop_plan,
    desktop_tool_result,
    self_query,
    reasoning_escalation: dict[str, Any],
    reasoning_advisory: dict[str, Any],
    grounding_contract: dict[str, Any],
    knowledge_hits: list[Any],
    kb,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    assistant_meta = {
        "mode": intent.mode,
        "intent": intent.intent,
        "control_mode": control["control_mode"],
        "action": control["action"],
        "reasoning_would_escalate": reasoning_escalation["should_escalate"],
        "reasoning_escalation_reason": reasoning_escalation["reason"],
        "reasoning_target_role": reasoning_escalation["target_role"],
        "reasoning_advisory_used": reasoning_advisory["used"],
        "session_id": session_id or "default",
        "turn_note": turn_note,
    }
    if desktop_plan.matched:
        assistant_meta["desktop_action"] = {
            "intent": desktop_plan.intent,
            "summary": desktop_plan.summary,
            "subject": desktop_plan.subject,
            "canonical_target": desktop_plan.canonical_target,
            "auto_execute": desktop_plan.auto_execute,
            "tool_status": (desktop_tool_result or {}).get("status"),
        }
    pending_action = control.get("pending_action") or _desktop_pending_action(desktop_plan, desktop_tool_result)
    if pending_action:
        assistant_meta["pending_action"] = pending_action
    memory_module.save_history_message(history, "assistant", content, meta=assistant_meta)

    result = {
        "content": content,
        "model": model,
        "mode": intent.mode,
        "control_mode": control["control_mode"],
        "action": control["action"],
        "intent": intent.intent,
        "complexity": intent.complexity,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "pending_action": pending_action,
        "desktop_action": {
            "matched": desktop_plan.matched,
            "intent": desktop_plan.intent,
            "summary": desktop_plan.summary,
            "subject": desktop_plan.subject,
            "auto_execute": desktop_plan.auto_execute,
            "tool_status": (desktop_tool_result or {}).get("status"),
        }
        if desktop_plan.matched
        else None,
        "self_query_type": self_query.query_type if self_query.activated else None,
        "reasoning_escalation": reasoning_escalation,
        "reasoning_advisory": reasoning_advisory,
        "grounding": grounding_contract,
        "knowledge_hits": [
            {
                "path": hit.path,
                "zone": hit.zone,
                "source": hit.source,
                "score": hit.score,
            }
            for hit in knowledge_hits
        ],
    }
    emit_event(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "control_mode": control["control_mode"],
            "action": control["action"],
            "intent": intent.intent,
            "model": model,
            "session_id": session_id or "default",
            "turn_note_last_mode": turn_note.get("last_mode"),
            "turn_note_open_loop": turn_note.get("open_loop"),
            "knowledge_hits": len(knowledge_hits),
            "self_query_type": self_query.query_type if self_query.activated else None,
            "reasoning_would_escalate": reasoning_escalation["should_escalate"],
            "reasoning_escalation_reason": reasoning_escalation["reason"],
            "reasoning_target_role": reasoning_escalation["target_role"],
            "reasoning_latency_ms": reasoning_advisory["latency_ms"],
            "reasoning_advisory_used": reasoning_advisory["used"],
            "reasoning_model": reasoning_advisory.get("model"),
            "reasoning_error": reasoning_advisory.get("error"),
            "intent_confidence_score": intent.confidence,
            "knowledge_conflict_score": memory_module.knowledge_conflict_score(kb),
            "answer_confidence_mode": grounding_contract.get("mode"),
            "answer_confidence_score": grounding_contract.get("confidence"),
            "execution_failure_reason": content if "failed" in content.lower() else None,
        },
    )
    return result
