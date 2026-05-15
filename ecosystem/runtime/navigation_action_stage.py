from __future__ import annotations

from ecosystem.kernel.intent import IntentDecision


async def handle_navigation_workflow_stage(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict,
    history,
    kb,
    memory_module,
    execution_module,
    client,
    models: dict[str, str],
    navigation_workflow_steps,
    event_emitter,
    build_desktop_action_tool_request,
    format_desktop_action_response,
    execute_browser_session_tool_action_async,
    build_navigation_interaction_request,
    format_navigation_interaction_response,
    run_navigation_read_step,
    finalize_short_circuit_turn,
    web_surface_metadata,
    trace_span,
):
    emit_event = event_emitter
    workflow_step_records: list[dict] = []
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
                desktop_request = build_desktop_action_tool_request(desktop_plan)
                desktop_tool_result = (
                    await execution_module.execute_tool_action_async(desktop_request)
                    if desktop_request is not None
                    else {"status": "blocked", "detail": "Desktop action request could not be built.", "output": {}}
                )
                step_content = format_desktop_action_response(desktop_plan, desktop_tool_result)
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
                interaction_tool_result = await execute_browser_session_tool_action_async(
                    build_navigation_interaction_request(interaction_request),
                    session_id=session_id,
                    execution_module=execution_module,
                )
                step_content = format_navigation_interaction_response(interaction_request, interaction_tool_result)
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
                read_result = await run_navigation_read_step(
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
    return finalize_short_circuit_turn(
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
        surface_metadata=web_surface_metadata(message),
        execution_failure_reason=None if overall_status == "completed" else overall_status,
        event_emitter=event_emitter,
    )


async def handle_navigation_interaction_stage(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict,
    history,
    kb,
    memory_module,
    execution_module,
    navigation_interaction_request,
    event_emitter,
    execute_browser_session_tool_action_async,
    build_navigation_interaction_request,
    format_navigation_interaction_response,
    finalize_short_circuit_turn,
    web_surface_metadata,
    trace_span,
):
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
        navigation_interaction_result = await execute_browser_session_tool_action_async(
            build_navigation_interaction_request(navigation_interaction_request),
            session_id=session_id,
            execution_module=execution_module,
        )
    content = format_navigation_interaction_response(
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
    return finalize_short_circuit_turn(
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
        surface_metadata=web_surface_metadata(message),
        event_emitter=event_emitter,
    )