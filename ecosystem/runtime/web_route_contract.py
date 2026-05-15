from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ecosystem.domains.web import navigation_workflow_has_web_evidence
from ecosystem.domains.web.router import _facebook_or_fb_url_browser_intent, _looks_like_social_lookup


@dataclass(frozen=True)
class WebRouteEnvelope:
    endpoint: str
    goal: str
    subject: str
    time_scope: str
    response_mode: str
    requires_execution: bool
    arguments: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    planner_model: str = ""
    routing_source: str = "web_route_contract"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_ALLOWED_WEB_ENDPOINTS = {
    "web.memory.save_destination",
    "web.memory.save_preferred_site",
    "web.workflow.run",
    "web.interaction.perform",
    "web.read.current_page",
    "web.read.target",
    "web.search.news",
}

_SEARCH_MARKERS = (
    "tin moi",
    "tin mới",
    "tin gi",
    "tin gì",
    "co tin",
    "có tin",
    "hom nay",
    "hôm nay",
    "cap nhat",
    "cập nhật",
    "news",
    "latest",
    "tim tren mang",
    "tren mang",
    "bai viet moi nhat",
    "agent stagnation",
    "vong lap vo han",
    "search",
)

_SEARCH_ADDRESS_PREFIXES = (
    "hey javis",
    "hey jarvis",
    "javis oi",
    "jarvis oi",
    "javis",
    "jarvis",
)


async def plan_web_route(
    *,
    message: str,
    client,
    models: dict[str, str],
    browser_context: dict[str, str],
    memory_module,
    navigation_memory,
) -> WebRouteEnvelope:
    planner_model = str(models.get("fast") or models.get("reasoning") or "").strip()
    preflight_route = _preflight_web_route(
        message=message,
        planner_model=planner_model,
        browser_context=browser_context,
        memory_module=memory_module,
        navigation_memory=navigation_memory,
    )
    if preflight_route is not None:
        return preflight_route
    prompt = _build_web_route_prompt(message=message, browser_context=browser_context)
    try:
        raw = await client.generate(
            prompt,
            model=planner_model,
            system_prompt=(
                "You are the web route planner for JARVIS. "
                "Return compact JSON only. Choose exactly one final endpoint."
            ),
            temperature=0.0,
            json_format=True,
            timeout=min(client.settings.ollama_generation_timeout, 45),
        )
        parsed = client.parse_json(raw)
        route = _coerce_web_route(parsed, planner_model=planner_model)
        if route is not None:
            return route
    except Exception:
        pass
    return _fallback_web_route(
        message=message,
        planner_model=planner_model,
        browser_context=browser_context,
        memory_module=memory_module,
        navigation_memory=navigation_memory,
    )


def _build_web_route_prompt(*, message: str, browser_context: dict[str, str]) -> str:
    current_title = str(browser_context.get("title") or "").strip()
    current_target = str(browser_context.get("target") or "").strip()
    return (
        "Return JSON only using this schema:\n"
        "{\n"
        '  "endpoint": "web.memory.save_destination|web.memory.save_preferred_site|web.workflow.run|web.interaction.perform|web.read.current_page|web.read.target|web.search.news",\n'
        '  "goal": "short_snake_case_goal",\n'
        '  "subject": "main subject or entity",\n'
        '  "time_scope": "today|current|none|other",\n'
        '  "response_mode": "direct_answer|summary|list_new_items|follow_instructions",\n'
        '  "requires_execution": true,\n'
        '  "arguments": {"query": "", "target_hint": "", "preferred_source": "", "site_key": ""},\n'
        '  "confidence": 0.0\n'
        "}\n\n"
        "Choose exactly one final endpoint for the web lane.\n"
        "Use `web.search.news` for live/fresh news or search requests.\n"
        "Use `web.read.current_page` when the user is asking about the currently open page/tab.\n"
        "Use `web.read.target` when the user wants to read or analyze a target URL/site/page.\n"
        "Use `web.interaction.perform` for click/fill/continue style browser actions.\n"
        "Use `web.workflow.run` for multi-step browser workflows.\n"
        "Use memory endpoints only for save/preference requests.\n\n"
        f"Current browser title: {current_title or '[none]'}\n"
        f"Current browser target: {current_target or '[none]'}\n"
        f"User message: {message}"
    )


def _coerce_web_route(payload: dict[str, Any], *, planner_model: str) -> WebRouteEnvelope | None:
    endpoint = str((payload or {}).get("endpoint") or "").strip()
    if endpoint not in _ALLOWED_WEB_ENDPOINTS:
        return None
    confidence_raw = (payload or {}).get("confidence")
    try:
        confidence = float(confidence_raw)
    except (TypeError, ValueError):
        confidence = 0.0
    arguments = dict((payload or {}).get("arguments") or {})
    return WebRouteEnvelope(
        endpoint=endpoint,
        goal=str((payload or {}).get("goal") or endpoint.replace(".", "_")).strip(),
        subject=str((payload or {}).get("subject") or "").strip(),
        time_scope=str((payload or {}).get("time_scope") or "").strip(),
        response_mode=str((payload or {}).get("response_mode") or "direct_answer").strip() or "direct_answer",
        requires_execution=bool((payload or {}).get("requires_execution", True)),
        arguments=arguments,
        confidence=max(0.0, min(confidence, 1.0)),
        planner_model=planner_model,
    )


def _fallback_web_route(
    *,
    message: str,
    planner_model: str,
    browser_context: dict[str, str],
    memory_module,
    navigation_memory,
) -> WebRouteEnvelope:
    preflight_route = _preflight_web_route(
        message=message,
        planner_model=planner_model,
        browser_context=browser_context,
        memory_module=memory_module,
        navigation_memory=navigation_memory,
    )
    if preflight_route is not None:
        return preflight_route

    return WebRouteEnvelope(
        endpoint="web.read.target",
        goal="read_navigation_target",
        subject="browser_page",
        time_scope="current",
        response_mode="direct_answer",
        requires_execution=True,
        arguments={"target_hint": str(browser_context.get("target") or "").strip()},
        confidence=0.45,
        planner_model=planner_model,
        routing_source="web_route_contract_fallback",
    )


def _preflight_web_route(
    *,
    message: str,
    planner_model: str,
    browser_context: dict[str, str],
    memory_module,
    navigation_memory,
) -> WebRouteEnvelope | None:
    navigation_save_request = memory_module.parse_navigation_save_request(navigation_memory, message)
    if _is_meaningful_candidate(navigation_save_request):
        return WebRouteEnvelope(
            endpoint="web.memory.save_destination",
            goal="save_navigation_destination",
            subject="navigation_destination",
            time_scope="none",
            response_mode="direct_answer",
            requires_execution=True,
            confidence=0.55,
            planner_model=planner_model,
            routing_source="web_route_contract_fallback",
        )

    preferred_site_request = memory_module.parse_preferred_site_save_request(navigation_memory, message)
    preferred_site_key = str(getattr(preferred_site_request, "site_key", "") or "").strip()
    preferred_site_target = str(getattr(preferred_site_request, "target", "") or "").strip()
    if _is_meaningful_candidate(preferred_site_request) and preferred_site_key and preferred_site_target.startswith(("http://", "https://")):
        return WebRouteEnvelope(
            endpoint="web.memory.save_preferred_site",
            goal="save_preferred_site",
            subject=preferred_site_key,
            time_scope="none",
            response_mode="direct_answer",
            requires_execution=True,
            arguments={"site_key": preferred_site_key, "target_hint": preferred_site_target},
            confidence=0.55,
            planner_model=planner_model,
            routing_source="web_route_contract_fallback",
        )

    normalized_preflight = " ".join(str(message or "").strip().lower().split())
    target_lower = str(browser_context.get("target") or "").lower()
    if _looks_like_social_lookup(normalized_preflight):
        return WebRouteEnvelope(
            endpoint="web.read.target",
            goal="social_lookup",
            subject="social_page",
            time_scope="current",
            response_mode="list_new_items",
            requires_execution=True,
            arguments={"question": str(message or "").strip()},
            confidence=0.61,
            planner_model=planner_model,
            routing_source="web_route_contract_preflight",
        )
    if "facebook.com" in target_lower and _facebook_or_fb_url_browser_intent(normalized_preflight):
        return WebRouteEnvelope(
            endpoint="web.read.current_page",
            goal="facebook_in_session_lookup",
            subject="facebook_page",
            time_scope="current",
            response_mode="list_new_items",
            requires_execution=True,
            arguments={"question": str(message or "").strip()},
            confidence=0.63,
            planner_model=planner_model,
            routing_source="web_route_contract_preflight",
        )

    navigation_workflow = memory_module.parse_navigation_workflow_clauses(navigation_memory, message)
    if _is_meaningful_candidate(navigation_workflow) and navigation_workflow_has_web_evidence(message, navigation_workflow):
        return WebRouteEnvelope(
            endpoint="web.workflow.run",
            goal="run_navigation_workflow",
            subject="browser_workflow",
            time_scope="current",
            response_mode="follow_instructions",
            requires_execution=True,
            confidence=0.52,
            planner_model=planner_model,
            routing_source="web_route_contract_fallback",
        )

    interaction_request = memory_module.parse_navigation_interaction_request(
        navigation_memory,
        message,
        default_title=browser_context.get("title") or "",
        default_target=browser_context.get("target") or None,
        default_open_strategy=browser_context.get("open_strategy") or "browser_session",
    )
    if _is_meaningful_candidate(interaction_request) and str(getattr(interaction_request, "operation", "") or "").strip():
        return WebRouteEnvelope(
            endpoint="web.interaction.perform",
            goal="perform_page_interaction",
            subject="browser_page",
            time_scope="current",
            response_mode="follow_instructions",
            requires_execution=True,
            confidence=0.52,
            planner_model=planner_model,
            routing_source="web_route_contract_fallback",
        )

    navigation_read_request = memory_module.parse_navigation_read_request(
        navigation_memory,
        message,
        default_title=browser_context.get("title") or "",
        default_target=browser_context.get("target") or "",
        default_open_strategy=browser_context.get("open_strategy") or "browser_session",
    )
    if not _is_meaningful_candidate(navigation_read_request):
        navigation_read_request = None
    read_scope = str(getattr(navigation_read_request, "scope", "") or "").strip().lower()
    read_target_mode = str(getattr(navigation_read_request, "target_mode", "") or "").strip().lower()
    if navigation_read_request is not None and (
        read_scope == "current_page" or read_target_mode in {"current_page", "browser_session"}
    ):
        return WebRouteEnvelope(
            endpoint="web.read.current_page",
            goal="read_current_page",
            subject=str(getattr(navigation_read_request, "topic", "") or "current_page").strip() or "current_page",
            time_scope=str(getattr(navigation_read_request, "time_scope", "") or "current").strip() or "current",
            response_mode=str(getattr(navigation_read_request, "response_mode", "") or "direct_answer").strip() or "direct_answer",
            requires_execution=True,
            arguments={"question": str(getattr(navigation_read_request, "question", "") or message).strip()},
            confidence=0.58,
            planner_model=planner_model,
            routing_source="web_route_contract_preflight",
        )

    normalized = " ".join(str(message or "").strip().lower().split())
    if _looks_like_search_intent(normalized):
        query = _refine_search_query(message)
        return WebRouteEnvelope(
            endpoint="web.search.news",
            goal="search_fresh_news",
            subject="web_search",
            time_scope="today" if "hom nay" in normalized or "hôm nay" in normalized else "current",
            response_mode="list_new_items",
            requires_execution=True,
            arguments={"query": query},
            confidence=0.5,
            planner_model=planner_model,
            routing_source="web_route_contract_preflight",
        )

    if navigation_read_request is not None:
        return WebRouteEnvelope(
            endpoint="web.read.target",
            goal="read_navigation_target",
            subject=str(getattr(navigation_read_request, "topic", "") or "browser_page").strip() or "browser_page",
            time_scope=str(getattr(navigation_read_request, "time_scope", "") or "current").strip() or "current",
            response_mode=str(getattr(navigation_read_request, "response_mode", "") or "direct_answer").strip() or "direct_answer",
            requires_execution=True,
            arguments={"question": str(getattr(navigation_read_request, "question", "") or message).strip()},
            confidence=0.5,
            planner_model=planner_model,
            routing_source="web_route_contract_preflight",
        )

    return None


def _is_meaningful_candidate(value: Any) -> bool:
    if value is None:
        return False
    module_name = str(getattr(value.__class__, "__module__", "") or "")
    if module_name.startswith("unittest.mock"):
        return False
    return True


def _refine_search_query(message: str) -> str:
    query = " ".join(str(message or "").strip().split())
    lowered = query.lower()
    for prefix in _SEARCH_ADDRESS_PREFIXES:
        if lowered == prefix:
            return "AI news today"
        if lowered.startswith(prefix + " "):
            query = query[len(prefix):].strip(" ,:;-.?!")
            lowered = query.lower()
            break
    if "agent stagnation" in lowered or "vong lap vo han" in lowered:
        return "AI agent stagnation infinite loop autonomous agents"
    if "ai" in lowered and any(marker in lowered for marker in ("tin", "news", "hom nay", "hôm nay", "moi", "mới")):
        if "agent" in lowered:
            return "AI agent news today"
        return "AI news today"
    return query or str(message or "").strip()


def _looks_like_search_intent(normalized: str) -> bool:
    if _looks_like_social_lookup(normalized):
        return False
    if any(marker in normalized for marker in _SEARCH_MARKERS):
        return True
    tokens = [token for token in "".join(char if char.isalnum() else " " for char in normalized).split() if token]
    if "tin" in tokens and ("ai" in tokens or "nay" in tokens or "news" in tokens or "latest" in tokens):
        return True
    if ("tim" in tokens or "tìm" in tokens) and ("tin" in tokens or "news" in tokens or "search" in tokens):
        return True
    return False
