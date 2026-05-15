from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.runtime.web_route_contract import WebRouteEnvelope


def web_route_from_envelope(
    route_envelope: dict[str, Any] | None,
    *,
    message: str,
    models: dict[str, str],
) -> WebRouteEnvelope | None:
    envelope = dict(route_envelope or {})
    if str(envelope.get("action_surface") or "").strip().lower() != "web":
        return None
    endpoint = str(envelope.get("endpoint") or "").strip()
    if endpoint not in {"web.read.target", "web.read.current_page", "web.search.news", "web.interaction.perform", "web.workflow.run"}:
        return None
    arguments = dict(envelope.get("arguments") or {})
    return WebRouteEnvelope(
        endpoint=endpoint,
        goal=endpoint.replace(".", "_"),
        subject=str(arguments.get("target_hint") or arguments.get("query") or "").strip(),
        time_scope="current",
        response_mode="summary" if endpoint.startswith("web.read") else "list_new_items",
        requires_execution=True,
        arguments=arguments,
        confidence=float(envelope.get("confidence") or 0.0),
        planner_model=str(models.get("fast") or models.get("reasoning") or "").strip(),
        routing_source="route_envelope",
    )


def navigation_save_request(memory_module, navigation_memory, message: str):
    parser = getattr(memory_module, "parse_navigation_save_request", None)
    if parser is not None:
        return parser(navigation_memory, message)
    return navigation_memory.parse_save_request(message)


def preferred_site_save_request(memory_module, navigation_memory, message: str):
    parser = getattr(memory_module, "parse_preferred_site_save_request", None)
    if parser is not None:
        return parser(navigation_memory, message)
    return getattr(navigation_memory, "parse_preferred_site_save_request", lambda value: None)(message)


def navigation_interaction_request(memory_module, navigation_memory, message: str, **kwargs):
    parser = getattr(memory_module, "parse_navigation_interaction_request", None)
    if parser is not None:
        return parser(navigation_memory, message, **kwargs)
    return navigation_memory.parse_interaction_request(message, **kwargs)


def navigation_read_request(memory_module, navigation_memory, message: str, **kwargs):
    parser = getattr(memory_module, "parse_navigation_read_request", None)
    if parser is not None:
        return parser(navigation_memory, message, **kwargs)
    return navigation_memory.parse_read_request(message, **kwargs)


def is_concrete_navigation_read_request(request: Any) -> bool:
    if request is None:
        return False
    operation = str(getattr(request, "operation", "") or "").strip().lower()
    target = str(getattr(request, "target", "") or "").strip()
    return operation in {"read", "analyze", "summarize"} and target.startswith(("http://", "https://"))


def build_current_page_read_request(route: WebRouteEnvelope, message: str, browser_context: dict[str, str]):
    route_arguments = dict(route.arguments or {})
    return SimpleNamespace(
        operation="analyze",
        title=str(browser_context.get("title") or route_arguments.get("title_hint") or "Current page").strip(),
        target=str(browser_context.get("target") or route_arguments.get("target") or "").strip(),
        open_strategy=str(browser_context.get("open_strategy") or "browser_session").strip() or "browser_session",
        question=str(route_arguments.get("question") or message).strip(),
        topic=str(route.subject or route_arguments.get("topic") or "current_page").strip(),
        time_scope=str(route.time_scope or route_arguments.get("time_scope") or "current").strip(),
        scope="current_page",
        target_mode="current_page",
        response_mode=str(route.response_mode or route_arguments.get("response_mode") or "direct_answer").strip() or "direct_answer",
    )


def build_target_read_request(
    route: WebRouteEnvelope,
    message: str,
    browser_context: dict[str, str],
    memory_module,
    navigation_memory,
):
    route_arguments = dict(route.arguments or {})
    target_hint = str(route_arguments.get("target_hint") or route_arguments.get("target") or "").strip()
    if not target_hint:
        match = re.search(r"https?://[^\s)>\]\"']+", str(message or ""), re.IGNORECASE)
        if match is not None:
            target_hint = match.group(0).rstrip(".,;")
    if target_hint:
        return SimpleNamespace(
            operation="analyze",
            title=str(route_arguments.get("title_hint") or route.subject or "Target page").strip(),
            target=target_hint,
            open_strategy="browser_fetch",
            question=str(route_arguments.get("question") or message).strip(),
            topic=str(route.subject or route_arguments.get("topic") or target_hint).strip(),
            time_scope=str(route.time_scope or route_arguments.get("time_scope") or "current").strip(),
            scope="target",
            target_mode="target",
            response_mode=str(route.response_mode or route_arguments.get("response_mode") or "summary").strip() or "summary",
        )
    return memory_module.parse_navigation_read_request(
        navigation_memory,
        message,
        default_title=browser_context["title"],
        default_target=browser_context["target"],
        default_open_strategy=browser_context["open_strategy"],
    )


def build_crawler_tool_request(url: str) -> ToolActionRequest:
    return ToolActionRequest(
        adapter_name="web_crawler",
        action="crawl_for_news",
        target=str(url or "").strip(),
        policy_approved=True,
        timeout_seconds=60,
    )


def build_extract_content_tool_request(url: str) -> ToolActionRequest:
    return ToolActionRequest(
        adapter_name="web_crawler",
        action="extract_content",
        target=str(url or "").strip(),
        policy_approved=True,
        timeout_seconds=60,
    )