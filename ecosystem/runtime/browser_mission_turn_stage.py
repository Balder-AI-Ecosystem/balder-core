from __future__ import annotations

from typing import Any
from urllib.parse import quote_plus

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.domains.office import OfficeAssistantModule
from ecosystem.kernel.intent import IntentDecision
from ecosystem.observability.tracing import trace_span
from ecosystem.runtime.browser_mission import BrowserMissionExecutor, BrowserMissionPlan


async def handle_browser_report_mission_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    mission_request: dict[str, Any],
    office_assistant_module_cls,
    finalize_short_circuit_turn,
    web_surface_metadata,
    event_emitter,
) -> dict[str, Any]:
    office_module = office_assistant_module_cls(
        state_dir=execution_module.tool_manager.state_dir,
        outputs_dir=execution_module.tool_manager.outputs_dir,
        connectors_module=execution_module.tool_manager.connectors_module,
    )
    subject = str(mission_request.get("subject") or "").strip()
    encoded_subject = quote_plus(subject)
    platform = str(mission_request.get("platform") or "facebook").strip() or "facebook"
    primary_target = f"https://www.facebook.com/search/top?q={encoded_subject}"
    primary_request = ToolActionRequest(
        adapter_name="web_browser",
        action="fetch",
        target=primary_target,
        policy_approved=True,
        timeout_seconds=30,
    )
    if platform.lower() == "facebook" and not bool(mission_request.get("navigation_only")):
        primary_request = ToolActionRequest(
            adapter_name="browser_session",
            action="observe_page",
            target=primary_target,
            parameters={
                "title": "Facebook",
                "window_title_hint": "Facebook",
                "goal": f"Open the Facebook group search results for {subject} and inspect the visible page for matching group information or recent posts.",
            },
            policy_approved=True,
            timeout_seconds=45,
        )
    plan = BrowserMissionPlan(
        goal=str(mission_request.get("goal") or message).strip(),
        subject=subject,
        platform=platform,
        primary_request=primary_request,
        report_title=str(mission_request.get("report_title") or "Browser Mission Report").strip(),
        report_file_name=str(mission_request.get("report_file_name") or "").strip(),
        write_report_to_drive=bool(mission_request.get("write_to_drive")),
    )
    executor = BrowserMissionExecutor(
        execute_request=execution_module.execute_tool_action_async,
        office_module=office_module,
    )
    with trace_span("browser_mission", label="Browser Mission"):
        event_emitter(
            "progress",
            {
                "step": "BROWSER_MISSION",
                "message": f"Running browser mission for {subject}.",
            },
        )
        payload = await executor.run(
            plan,
            session_id=session_id,
            context_scope={"session_id": session_id, "channel_id": "chat", "provider": "chat"},
        )
    report = dict(payload.get("report") or {})
    drive_file = dict(report.get("drive_file") or {})
    drive_url = str(drive_file.get("web_view_link") or "").strip()
    content_lines = [
        f"Da chay browser mission cho `{subject}`.",
        f"So lan thu: {len(list(payload.get('attempts') or []))}.",
        str(payload.get("detail") or "").strip(),
    ]
    if drive_url:
        content_lines.append(f"Da tao report tren Drive: {drive_url}")
    elif str(report.get("drive_write_status") or "").strip() == "completed":
        content_lines.append("Da tao report tren Drive.")
    else:
        content_lines.append(str(report.get("detail") or "Report draft da duoc tao.").strip())
    intent = IntentDecision(
        intent="browser_report_mission",
        mode="chat",
        complexity="medium",
        needs_knowledge=False,
        needs_execution=True,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    mission_detail = {
        "goal": payload.get("goal"),
        "subject": payload.get("subject"),
        "status": payload.get("status"),
        "attempt_count": len(list(payload.get("attempts") or [])),
        "attempts": list(payload.get("attempts") or []),
        "report": report,
    }
    return finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content="\n".join(line for line in content_lines if line),
        model="browser_mission",
        action="browser_report_mission",
        primary_lane="tool",
        detail_key="browser_mission",
        detail_value=mission_detail,
        result_sections={"browser_mission": mission_detail},
        surface_metadata=web_surface_metadata(message),
        execution_failure_reason=None if str(payload.get("status") or "") == "completed" else str(payload.get("status") or ""),
        event_emitter=event_emitter,
    )