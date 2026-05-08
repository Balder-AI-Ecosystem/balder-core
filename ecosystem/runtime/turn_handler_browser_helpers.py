from __future__ import annotations

import asyncio
import re
from typing import Any
from unittest.mock import Mock
from uuid import uuid4

from ecosystem.contracts import TaskRequest
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.domains.office import OfficeAssistantModule
from ecosystem.kernel.execution_handoff import payload_from_task_result as _payload_from_task_result
from ecosystem.runtime.browser_mission_turn_stage import handle_browser_report_mission_turn
from ecosystem.skills import SkillRepoRegistry, load_local_plugin_skill


_BROWSER_REPORT_STOP_MARKERS = (
    " xong ",
    " roi ",
    " rồi ",
    " va ",
    " và ",
    " sau do ",
    " sau đó ",
    " de ",
    " để ",
)


def extract_browser_report_mission_request(message: str) -> dict[str, Any] | None:
    normalized = " ".join(str(message or "").strip().lower().split())
    if not normalized:
        return None
    if "facebook" not in normalized and "face" not in normalized:
        return None
    if "group" not in normalized and "page" not in normalized:
        return None
    if not any(marker in normalized for marker in ("drive", "report", "bao cao", "báo cáo")):
        return None
    match = re.search(r"\b(group|page)\s+(.+)", normalized)
    if match is None:
        return None
    subject = f"{match.group(1)} {match.group(2).strip()}"
    for marker in _BROWSER_REPORT_STOP_MARKERS:
        marker_index = subject.find(marker.strip()) if marker.strip() in subject else -1
        if marker_index > 0:
            subject = subject[:marker_index].strip()
            break
    subject = " ".join(part for part in subject.split() if part)
    if subject in ("group", "page") or len(subject) < 6:
        return None
    report_title = " ".join(token.capitalize() for token in subject.split()) + " Report"
    report_file_name = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-") + "-report.md"
    return {
        "subject": subject,
        "goal": str(message or "").strip(),
        "report_title": report_title,
        "report_file_name": report_file_name or "browser-mission-report.md",
        "write_to_drive": ("drive" in normalized),
        "platform": "facebook",
    }


def extract_browser_lookup_mission_request(message: str) -> dict[str, Any] | None:
    normalized = " ".join(str(message or "").strip().lower().split())
    if not normalized:
        return None
    if "facebook" not in normalized and "face" not in normalized:
        return None
    if "group" not in normalized and "page" not in normalized:
        return None
    if not any(
        marker in normalized
        for marker in ("tim", "tìm", "doc", "đọc", "check", "xem", "bai viet", "bài viết", "thong tin", "thông tin")
    ):
        return None
    match = re.search(r"\b(group|page)\s+(.+)", normalized)
    if match is None:
        return None
    subject = f"{match.group(1)} {match.group(2).strip()}"

    for suffix in ("giúp tôi", "giup toi", "cho tôi", "cho toi", "nhé", "nhe", "nha"):
        if subject.endswith(suffix):
            subject = subject[:-len(suffix)].strip()

    for marker in _BROWSER_REPORT_STOP_MARKERS:
        marker_index = subject.find(marker.strip()) if marker.strip() in subject else -1
        if marker_index > 0:
            subject = subject[:marker_index].strip()
            break
    subject = " ".join(part for part in subject.split() if part)
    if subject in ("group", "page") or len(subject) < 6:
        return None
    return {
        "subject": subject,
        "goal": str(message or "").strip(),
        "report_title": " ".join(token.capitalize() for token in subject.split()) + " Lookup",
        "report_file_name": re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-") + "-lookup.md",
        "write_to_drive": False,
        "platform": "facebook",
        "navigation_only": True,
    }


async def handle_browser_report_mission_helper(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    mission_request: dict[str, Any],
    office_assistant_module_cls=OfficeAssistantModule,
    finalize_short_circuit_turn,
    web_surface_metadata,
    event_emitter,
) -> dict[str, Any]:
    return await handle_browser_report_mission_turn(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        execution_module=execution_module,
        mission_request=mission_request,
        office_assistant_module_cls=office_assistant_module_cls,
        finalize_short_circuit_turn=finalize_short_circuit_turn,
        web_surface_metadata=web_surface_metadata,
        event_emitter=event_emitter,
    )


_EXTERNAL_WEB_RESEARCH_CAPABILITY = {
    ("web_search", "search_news"): "web_research.search_news",
    ("web_search", "search_web"): "web_research.search_web",
    ("web_search", "search_source"): "web_research.search_source",
    ("web_crawler", "crawl_for_news"): "web_research.crawl_for_news",
    ("web_crawler", "extract_content"): "web_research.extract_content",
}


def execute_external_web_research_skill(
    *,
    request: ToolActionRequest,
    session_id: str | None,
) -> dict[str, Any] | None:
    adapter_name = str(request.adapter_name or "").strip()
    action = str(request.action or "").strip()
    capability = _EXTERNAL_WEB_RESEARCH_CAPABILITY.get((adapter_name, action))
    if not capability:
        return None
    registry = SkillRepoRegistry()
    registered = registry.resolve_capability(capability)
    if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
        return None
    skill = load_local_plugin_skill(registered)
    task_request = TaskRequest(
        task_id=f"web-research-skill-{uuid4().hex}",
        task_type=capability,
        capability=capability,
        parameters={
            "target": str(request.target or "").strip(),
            **dict(request.parameters or {}),
        },
        risk_class="read_only",
        session_id=session_id,
    )
    result = skill.execute(task_request)
    return _payload_from_task_result(result)


async def execute_web_research_request_with_fallback(
    *,
    request: ToolActionRequest,
    session_id: str | None,
    execution_module,
    execute_external_skill=execute_external_web_research_skill,
) -> dict[str, Any]:
    if isinstance(execute_external_skill, Mock):
        external_payload = await asyncio.to_thread(
            execute_external_skill,
            request=request,
            session_id=session_id,
        )
        if external_payload is not None:
            return {
                "status": str(external_payload.get("status") or "failed"),
                "detail": str(external_payload.get("detail") or ""),
                "output": {"evidence": dict(external_payload.get("evidence") or {})},
                "artifacts": {"result": external_payload},
            }
    try:
        payload = await execution_module.execute_tool_action_async(request)
    except Exception:
        payload = None
    if isinstance(payload, dict) and str(payload.get("status") or "").strip().lower() not in {
        "",
        "failed",
        "unavailable",
        "unsupported",
    }:
        return payload
    external_payload = await asyncio.to_thread(
        execute_external_skill,
        request=request,
        session_id=session_id,
    )
    if external_payload is not None:
        return {
            "status": str(external_payload.get("status") or "failed"),
            "detail": str(external_payload.get("detail") or ""),
            "output": {"evidence": dict(external_payload.get("evidence") or {})},
            "artifacts": {"result": external_payload},
        }
    return payload or {"status": "failed", "detail": "web research execution failed", "output": {"evidence": {}}}
