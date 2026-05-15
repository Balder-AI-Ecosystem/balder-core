from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import ToolActionManager, ToolActionRequest, route_desktop_action
from ecosystem.intelligence.llm_serving import LLMClient
from ecosystem.kernel.execution_handoff import build_browser_fetch_request, execute_browser_session_tool_action_sync
from ecosystem.domains.memory.navigation import NavigationMemory


INTERACTIVE_BROWSER_DOMAINS = {
    "facebook.com",
    "messenger.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "chatgpt.com",
    "mail.google.com",
    "drive.google.com",
    "docs.google.com",
    "sheets.google.com",
    "calendar.google.com",
    "web.whatsapp.com",
    "chat.zalo.me",
}


def _navigation_temporal_grounding(read_request) -> dict[str, str]:
    settings = get_settings()
    timezone_name = str(getattr(settings, "runtime_timezone", "") or "UTC").strip() or "UTC"
    try:
        zone = ZoneInfo(timezone_name)
    except Exception:
        zone = timezone.utc
        timezone_name = "UTC"
    local_now = datetime.now(timezone.utc).astimezone(zone)
    return {
        "local_datetime": local_now.isoformat(),
        "local_date": local_now.date().isoformat(),
        "local_weekday": local_now.strftime("%A"),
        "timezone": timezone_name,
        "query_time_scope": str(getattr(read_request, "time_scope", "") or "").strip(),
    }


def _navigation_goal_from_parse(read_request) -> str:
    question = str(getattr(read_request, "question", "") or "").strip()
    response_mode = str(getattr(read_request, "response_mode", "") or "").strip()
    topic = str(getattr(read_request, "topic", "") or "").strip()
    time_scope = str(getattr(read_request, "time_scope", "") or "").strip()
    if question:
        return f"Answer the user's question based on the visible browser page: {question}"
    if response_mode == "list_new_items":
        return (
            "List the newest or most relevant visible items on the page"
            + (f" for topic `{topic}`." if topic else ".")
        )
    if response_mode == "summarize_updates":
        return (
            "Summarize the visible updates on the page in Vietnamese"
            + (f", focusing on `{time_scope}`." if time_scope else ".")
        )
    if response_mode == "analyze_page":
        return "Analyze the visible browser page in Vietnamese and call out important details and next actions."
    operation = str(getattr(read_request, "operation", "") or "").strip()
    goal_map = {
        "read": "Describe the visible browser page and extract the important visible content.",
        "summarize": "Summarize the visible browser page in Vietnamese.",
        "analyze": "Analyze the visible browser page in Vietnamese and call out important details and next actions.",
    }
    return goal_map.get(operation, "Describe the visible browser page.")


def _format_navigation_memory_response(save_result) -> str:
    operation = str(getattr(save_result, "operation", "") or "").strip().lower()
    destination = getattr(save_result, "destination", None)
    title = str(getattr(destination, "title", "") or getattr(destination, "id", "") or "destination").strip()
    target = str(getattr(destination, "target", "")).strip()
    if operation == "created":
        return f"Da luu destination `{title}` -> `{target}`."
    if operation == "updated":
        return f"Da cap nhat destination `{title}` -> `{target}`."
    return f"Destination `{title}` da ton tai va dang tro toi `{target}`."


def _build_navigation_fetch_request(read_request) -> ToolActionRequest:
    return build_browser_fetch_request(
        str(getattr(read_request, "target", None) or "").strip(),
        timeout_seconds=30,
    )


def _build_navigation_browser_session_request(read_request) -> ToolActionRequest:
    return ToolActionRequest(
        adapter_name="browser_session",
        action="observe_page",
        target=getattr(read_request, "target", None),
        parameters={
            "title": getattr(read_request, "title", None),
            "window_title_hint": getattr(read_request, "title", None),
            "goal": _navigation_goal_from_parse(read_request),
        },
        policy_approved=True,
        timeout_seconds=45,
    )


def _build_navigation_interaction_request(interaction_request) -> ToolActionRequest:
    operation = str(getattr(interaction_request, "operation", "") or "").strip().lower()
    title = str(getattr(interaction_request, "title", "") or "").strip()
    navigation_target = getattr(interaction_request, "target", None)
    parameters = {
        "title": title,
        "window_title_hint": title,
        "navigation_target": navigation_target,
    }
    if operation == "click":
        parameters["goal"] = (
            f"Locate the visible control or text `{getattr(interaction_request, 'label', '')}` and click it."
        )
        return ToolActionRequest(
            adapter_name="browser_session",
            action="click_text",
            target=getattr(interaction_request, "label", None),
            parameters=parameters,
            policy_approved=True,
            timeout_seconds=45,
        )
    parameters.update(
        {
            "value": getattr(interaction_request, "value", ""),
            "clear_first": True,
            "submit": bool(getattr(interaction_request, "submit", False)),
            "goal": (
                f"Locate the visible input field or form control associated with "
                f"`{getattr(interaction_request, 'label', '')}` and fill it."
            ),
        }
    )
    return ToolActionRequest(
        adapter_name="browser_session",
        action="fill_field",
        target=getattr(interaction_request, "label", None),
        parameters=parameters,
        policy_approved=True,
        timeout_seconds=45,
    )


def _parse_navigation_workflow_steps(
    message: str,
    navigation_memory: NavigationMemory,
    *,
    settings,
    workflow_clause_parser=None,
    interaction_parser=None,
    read_parser=None,
) -> list[dict[str, Any]] | None:
    workflow_clause_parser = workflow_clause_parser or (lambda memory, value: memory.parse_workflow_clauses(value))
    interaction_parser = interaction_parser or (
        lambda memory, value, **kwargs: memory.parse_interaction_request(value, **kwargs)
    )
    read_parser = read_parser or (lambda memory, value, **kwargs: memory.parse_read_request(value, **kwargs))
    clauses = workflow_clause_parser(navigation_memory, message)
    if not isinstance(clauses, (list, tuple)):
        return None
    normalized_clauses = [str(clause).strip() for clause in clauses if str(clause).strip()]
    if len(normalized_clauses) < 2:
        return None
    steps: list[dict[str, Any]] = []
    browser_context = {
        "title": "",
        "target": "",
        "open_strategy": "browser_session",
    }
    for clause in normalized_clauses:
        desktop_plan = route_desktop_action(clause, settings=settings)
        if getattr(desktop_plan, "matched", False):
            steps.append({"kind": "desktop", "clause": clause, "plan": desktop_plan})
            if str(getattr(desktop_plan, "intent", "") or "").strip() == "open_browser_url":
                browser_context["target"] = str(
                    getattr(desktop_plan, "canonical_target", "") or getattr(desktop_plan, "target", "") or ""
                ).strip()
                browser_context["title"] = (
                    str(getattr(desktop_plan, "subject", "") or "").strip()
                    or str(urlparse(browser_context["target"]).netloc or "").strip()
                )
                browser_context["open_strategy"] = "browser_session"
            continue
        interaction_request = interaction_parser(
            navigation_memory,
            clause,
            default_title=browser_context["title"],
            default_target=browser_context["target"] or None,
            default_open_strategy=browser_context["open_strategy"],
        )
        if interaction_request is not None:
            steps.append({"kind": "interaction", "clause": clause, "request": interaction_request})
            browser_context["title"] = str(getattr(interaction_request, "title", "") or browser_context["title"]).strip()
            browser_context["target"] = str(getattr(interaction_request, "target", "") or browser_context["target"]).strip()
            browser_context["open_strategy"] = (
                str(getattr(interaction_request, "open_strategy", "") or browser_context["open_strategy"]).strip()
                or "browser_session"
            )
            continue
        read_request = read_parser(
            navigation_memory,
            clause,
            default_title=browser_context["title"],
            default_target=browser_context["target"],
            default_open_strategy=browser_context["open_strategy"],
        )
        if read_request is not None:
            steps.append({"kind": "read", "clause": clause, "request": read_request})
            browser_context["title"] = str(getattr(read_request, "title", "") or browser_context["title"]).strip()
            browser_context["target"] = str(getattr(read_request, "target", "") or browser_context["target"]).strip()
            browser_context["open_strategy"] = (
                str(getattr(read_request, "open_strategy", "") or browser_context["open_strategy"]).strip()
                or "browser_session"
            )
            continue
        return None
    return steps if len(steps) >= 2 else None


async def _run_navigation_read_step(
    read_request,
    *,
    tool_manager: ToolActionManager,
    client: LLMClient,
    models: dict[str, str],
) -> dict[str, Any]:
    navigation_tool_result: dict[str, Any] | None = None
    browser_session_result: dict[str, Any] | None = None
    prefer_browser_session = _should_prefer_browser_session(read_request)

    if prefer_browser_session:
        browser_session_result = await asyncio.to_thread(
            execute_browser_session_tool_action_sync,
            _build_navigation_browser_session_request(read_request),
            tool_manager=tool_manager,
        )
        if str(browser_session_result.get("status") or "").strip() != "completed":
            navigation_tool_result = await asyncio.to_thread(
                tool_manager.execute,
                _build_navigation_fetch_request(read_request),
            )
    else:
        navigation_tool_result = await asyncio.to_thread(
            tool_manager.execute,
            _build_navigation_fetch_request(read_request),
        )
        if str(navigation_tool_result.get("status") or "").strip() != "completed":
            browser_session_result = await asyncio.to_thread(
                execute_browser_session_tool_action_sync,
                _build_navigation_browser_session_request(read_request),
                tool_manager=tool_manager,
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
            content = _format_navigation_browser_session_response(read_request, browser_session_result)
            model = "browser_session"
            final_status = str(browser_session_result.get("status") or "failed")
        else:
            content = _format_navigation_fetch_response(read_request, navigation_tool_result or {})
            model = "browser_fetch"
            final_status = str((navigation_tool_result or {}).get("status") or "failed")
    elif getattr(read_request, "operation", "") == "read":
        if active_read_lane == "browser_session":
            content = _format_navigation_browser_session_response(read_request, active_read_result)
            model = str((((active_read_result.get("output") or {}).get("evidence") or {}).get("model")) or "browser_session")
        else:
            content = _format_navigation_fetch_response(read_request, active_read_result)
        final_status = str(active_read_result.get("status") or "completed")
    else:
        if active_read_lane == "browser_session":
            analysis_prompt = _build_navigation_browser_session_analysis_prompt(read_request, active_read_result)
        else:
            analysis_prompt = _build_navigation_analysis_prompt(read_request, active_read_result)
        op = str(getattr(read_request, "operation", "") or "").strip().lower()
        tm = str(getattr(read_request, "target_mode", "") or "").strip()
        if op == "analyze" and tm == "web_search":
            model = models["fast"]
        else:
            model = models["reasoning"] if op == "analyze" else models["fast"]
        try:
            nav_system = ""
            if not str(model).strip().lower().startswith("gemma4"):
                nav_system = (
                    "Tra loi bang tieng Viet, dua tren noi dung web da quan sat hoac trich xuat."
                )
            content = await client.generate(
                analysis_prompt,
                model=model,
                system_prompt=nav_system,
                temperature=0.2,
                timeout=client.settings.ollama_generation_timeout,
            )
            final_status = str(active_read_result.get("status") or "completed")
        except Exception:
            content = (
                _format_navigation_browser_session_response(read_request, active_read_result)
                if active_read_lane == "browser_session"
                else _format_navigation_fetch_response(read_request, active_read_result)
            )
            model = "browser_session" if active_read_lane == "browser_session" else "browser_fetch"
            final_status = str(active_read_result.get("status") or "completed")

    return {
        "content": content,
        "model": model,
        "status": final_status,
        "tool_status": (navigation_tool_result or {}).get("status"),
        "browser_session_status": (browser_session_result or {}).get("status"),
        "browser_session_used": active_read_lane == "browser_session",
        "visual_fallback_used": browser_session_result is not None and not prefer_browser_session,
    }


def _should_prefer_browser_session(read_request) -> bool:
    target_mode = str(getattr(read_request, "target_mode", "") or "").strip()
    if target_mode == "web_search":
        return False
    target_raw = str(getattr(read_request, "target", "") or "").strip().lower()
    if any(domain in target_raw for domain in ("duckduckgo.com", "google.com/search", "bing.com/search")):
        return False
    strategy = str(getattr(read_request, "open_strategy", "") or "").strip().lower()
    if strategy == "browser_session":
        return True
    host = str(urlparse(str(getattr(read_request, "target", "") or "")).netloc or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return False
    return host in INTERACTIVE_BROWSER_DOMAINS


def _format_navigation_fetch_response(read_request, tool_result: dict[str, Any]) -> str:
    status = str(tool_result.get("status") or "").strip()
    detail = str(tool_result.get("detail") or "").strip()
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})
    title = str(evidence.get("title") or getattr(read_request, "title", "") or "khong ro tieu de").strip()
    source = str(evidence.get("source") or getattr(read_request, "target", "")).strip()
    snippet = str(evidence.get("snippet") or "").strip()
    if status == "completed":
        if snippet:
            return f"Da doc `{title}` tu `{source}`. Tom tat nhanh: {snippet}"
        return f"Da doc `{title}` tu `{source}`."
    if status == "blocked":
        return f"Khong the doc noi dung tu `{source}`: {detail or 'request bi chan'}"
    return f"Doc noi dung that bai cho `{source}`: {detail or 'khong co chi tiet loi'}"


def _format_navigation_browser_session_response(read_request, tool_result: dict[str, Any]) -> str:
    status = str(tool_result.get("status") or "").strip()
    detail = str(tool_result.get("detail") or "").strip()
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})
    summary = str(evidence.get("summary") or "").strip()
    visible_text = str(evidence.get("visible_text") or "").strip()
    source = str(evidence.get("target") or getattr(read_request, "target", "") or "").strip()
    window_title = str(evidence.get("window_title") or "").strip()
    if status != "completed":
        return f"Khong the quan sat giao dien cho `{source}`: {detail or 'khong co chi tiet loi'}"
    prefix = f"Da quan sat giao dien cho `{source}`"
    if window_title:
        prefix += f" trong window `{window_title}`"
    if summary:
        return f"{prefix}. {summary}"
    if visible_text:
        return f"{prefix}. Noi dung nhin thay: {visible_text[:400]}"
    return f"{prefix}, nhung chua trich xuat duoc noi dung ro rang."


def _format_navigation_interaction_response(interaction_request, tool_result: dict[str, Any]) -> str:
    status = str(tool_result.get("status") or "").strip()
    detail = str(tool_result.get("detail") or "").strip()
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})
    post_action = dict(evidence.get("post_action") or {})
    operation = str(getattr(interaction_request, "operation", "") or "").strip().lower()
    label = str(getattr(interaction_request, "label", "") or "").strip() or "target"
    destination = (
        str(getattr(interaction_request, "target", "") or "").strip()
        or str(getattr(interaction_request, "title", "") or "").strip()
        or str(evidence.get("window_title") or "").strip()
        or "browser hien tai"
    )
    if status == "completed":
        observation_suffix = ""
        if bool(post_action.get("ui_changed")):
            observation_suffix = " Giao dien da thay doi sau thao tac."
        elif str(post_action.get("summary") or "").strip():
            observation_suffix = f" Quan sat sau thao tac: {str(post_action.get('summary') or '').strip()}"
        elif bool(post_action.get("observed")):
            observation_suffix = " Da quan sat lai giao dien sau thao tac."
        if operation == "fill":
            suffix = " va gui." if bool(evidence.get("submitted")) else "."
            return f"Da dien truong `{label}` tren `{destination}`{suffix}{observation_suffix}"
        return f"Da bam `{label}` tren `{destination}`.{observation_suffix}"
    if status == "blocked":
        return f"Khong the thao tac `{label}` tren `{destination}`: {detail or 'khong co chi tiet loi'}"
    return f"Thao tac browser that bai cho `{label}` tren `{destination}`: {detail or 'khong co chi tiet loi'}"


def _build_navigation_analysis_prompt(read_request, tool_result: dict[str, Any]) -> str:
    target_mode = str(getattr(read_request, "target_mode", "") or "").strip()
    if target_mode == "web_search":
        return _build_web_search_analysis_prompt(read_request, tool_result)
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})
    title = str(evidence.get("title") or getattr(read_request, "title", "") or "Unknown page").strip()
    source = str(evidence.get("source") or getattr(read_request, "target", "")).strip()
    snippet = str(evidence.get("snippet") or "").strip()
    content_text = str(evidence.get("content_text") or "").strip()
    operation = str(getattr(read_request, "operation", "") or "").strip()
    question = str(getattr(read_request, "question", "") or "").strip()
    temporal = _navigation_temporal_grounding(read_request)
    head = (
        question
        if question
        else ("Tom tat noi dung sau." if operation == "summarize" else "Noi dung trang:")
    )
    block = "\n\n".join(
        part for part in (
            f"Ngay: {temporal['local_date']}",
            title,
            source,
            (snippet if snippet else None),
            content_text[:8000] if content_text else None,
        )
        if part
    )
    return f"{head}\n\n{block}\n\n(Chi dung thong tin trong doan tren.)"


def _build_web_search_analysis_prompt(read_request, tool_result: dict[str, Any]) -> str:
    """User text + trich tim kiem; Gemma4 doc ngữ canh tot — chi mot hang filter chong bia."""
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})
    source = str(evidence.get("source") or getattr(read_request, "target", "")).strip()
    snippet = str(evidence.get("snippet") or "").strip()
    content_text = str(evidence.get("content_text") or "").strip()
    question = str(getattr(read_request, "question", "") or "").strip()
    body = content_text if content_text else snippet
    cap = 6000
    return f"{question}\n\n{source}\n\n{body[:cap]}\n\n(Chi dung thong tin trong doan tren.)"


def _build_navigation_browser_session_analysis_prompt(read_request, tool_result: dict[str, Any]) -> str:
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})
    operation = str(getattr(read_request, "operation", "") or "").strip()
    question = str(getattr(read_request, "question", "") or "").strip()
    target = str(evidence.get("target") or getattr(read_request, "target", "") or "").strip()
    summary = str(evidence.get("summary") or "").strip()
    visible = str(evidence.get("visible_text") or "").strip()[:8000]
    head = (
        question
        if question
        else ("Tom tat man hinh dang mo." if operation == "summarize" else "Man hinh:")
    )
    block = "\n\n".join(part for part in (target, summary, visible) if part)
    return f"{head}\n\n{block}\n\n(Chi dung thong tin trong doan tren.)"
