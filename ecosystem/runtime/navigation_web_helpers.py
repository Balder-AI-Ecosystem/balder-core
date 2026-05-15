from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ecosystem.domains.web import classify_web_bucket, classify_web_handler_family
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.runtime.web_route_contract import WebRouteEnvelope


def read_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def is_external_browser_url(value: str) -> bool:
    target = str(value or "").strip().lower()
    return target.startswith("http://") or target.startswith("https://")


def current_browser_context(settings) -> dict[str, str]:
    extension_session = read_json_file(Path(settings.state_dir) / "browser_extension" / "session.json")
    extension_url = str(extension_session.get("url") or "").strip()
    extension_title = str(extension_session.get("title") or "").strip()
    if is_external_browser_url(extension_url):
        return {
            "title": extension_title,
            "target": extension_url,
            "open_strategy": "browser_session",
        }
    debug_status = read_json_file(Path(settings.state_dir) / "browser_debug" / "status.json")
    debug_url = str(debug_status.get("last_page_url") or "").strip()
    debug_title = str(debug_status.get("last_page_title") or "").strip()
    if is_external_browser_url(debug_url):
        return {
            "title": debug_title,
            "target": debug_url,
            "open_strategy": "browser_session",
        }
    return {"title": "", "target": "", "open_strategy": "browser_session"}


def navigation_temporal_detail(navigation_read_request) -> dict[str, str]:
    question = str(getattr(navigation_read_request, "question", "") or "").strip()
    return {
        "question": question,
        "topic": str(getattr(navigation_read_request, "topic", "") or "").strip(),
        "time_scope": str(getattr(navigation_read_request, "time_scope", "") or "").strip(),
        "scope": str(getattr(navigation_read_request, "scope", "") or "").strip(),
        "target_mode": str(getattr(navigation_read_request, "target_mode", "") or "").strip(),
        "response_mode": str(getattr(navigation_read_request, "response_mode", "") or "").strip(),
    }


def web_surface_metadata(message: str) -> dict[str, str]:
    return {
        "turn_kind": "action",
        "action_surface": "web",
        "domain_bucket": classify_web_bucket(message),
        "handler_family": classify_web_handler_family(message),
        "routing_source": "web_router",
        "entry_module": "research",
    }


SEARCH_TRIGGER_MARKERS = (
    "tin moi",
    "tin mới",
    "tin gi",
    "tin gì",
    "co tin",
    "có tin",
    "hom nay",
    "hôm nay",
    "news",
    "latest",
    "cap nhat",
    "cập nhật",
    "co gi moi",
    "có gì mới",
    "tim kiem",
    "tìm kiếm",
    "tim tren mang",
    "tren mang",
    "bai viet moi nhat",
    "agent stagnation",
    "vong lap vo han",
    "search",
)

SEARCH_ADDRESS_PREFIXES = (
    "hey javis",
    "hey jarvis",
    "javis oi",
    "jarvis oi",
    "javis",
    "jarvis",
)


def search_tokens(message: str) -> list[str]:
    normalized = " ".join(str(message or "").strip().lower().split())
    return [token for token in re.sub(r"[^0-9a-z]+", " ", normalized).split() if token]


def looks_like_web_search_request(message: str) -> bool:
    normalized = " ".join(str(message or "").strip().lower().split())
    if not normalized:
        return False
    if normalized.startswith(("mo ", "mở ", "open ")):
        return False
    if any(marker in normalized for marker in SEARCH_TRIGGER_MARKERS):
        return True
    tokens = search_tokens(message)
    if "tin" in tokens and ("nay" in tokens or "news" in tokens or "latest" in tokens or "search" in tokens or "ai" in tokens):
        return True
    if "search" in tokens or ("tim" in tokens and "kiem" in tokens):
        return True
    return False


def sanitize_search_query(message: str) -> str:
    query = " ".join(str(message or "").strip().split())
    lowered = query.lower()
    for prefix in SEARCH_ADDRESS_PREFIXES:
        if lowered == prefix:
            return ""
        if lowered.startswith(prefix + " "):
            query = query[len(prefix):].strip(" ,:;-.?!")
            lowered = query.lower()
            break
    if lowered.endswith(" ko"):
        query = query[:-3].rstrip()
    elif lowered.endswith(" khong"):
        query = query[:-6].rstrip()
    elif lowered.endswith(" không"):
        query = query[:-5].rstrip()
    return query or " ".join(str(message or "").strip().split())


def refine_news_search_query(query: str) -> str:
    normalized = " ".join(str(query or "").strip().lower().split())
    tokens = search_tokens(query)
    if "agent stagnation" in normalized or "vong lap vo han" in normalized:
        return "AI agent stagnation infinite loop autonomous agents"
    if "tin" in tokens and "ai" in tokens and ("nay" in tokens or "moi" in tokens or "news" in tokens or "latest" in tokens):
        if "agent" in tokens:
            return "AI agent news today"
        return "AI news today"
    replacements = {
        "hom nay co tin gi ve ai": "AI news today",
        "hôm nay có tin gì về ai": "AI news today",
        "co tin gi ve ai": "AI news today",
        "có tin gì về ai": "AI news today",
        "tin moi ve ai": "AI news today",
        "tin mới về ai": "AI news today",
        "hom nay co tin gi moi ve ai": "AI news today",
        "hôm nay có tin gì mới về ai": "AI news today",
        "hom nay co tin gi ve ai agent": "AI agent news today",
        "hôm nay có tin gì về ai agent": "AI agent news today",
    }
    for source_text, target_text in replacements.items():
        if normalized == source_text:
            return target_text
    for prefix in (
        "hom nay co tin gi ve ",
        "hôm nay có tin gì về ",
        "hom nay co tin gi moi ve ",
        "hôm nay có tin gì mới về ",
        "co tin gi ve ",
        "có tin gì về ",
        "tin moi ve ",
        "tin mới về ",
    ):
        if normalized.startswith(prefix):
            topic = str(query or "").strip()[len(prefix):].strip(" ,:;-.?!")
            if topic:
                return f"{topic} news today"
    return query


def search_candidate_urls(search_evidence: dict[str, Any]) -> list[str]:
    candidates: list[str] = []
    article_urls = search_evidence.get("article_urls") or []
    if isinstance(article_urls, list):
        for value in article_urls:
            url = str(value or "").strip()
            if url and url not in candidates:
                candidates.append(url)
    primary_url = str(search_evidence.get("primary_url") or "").strip()
    if primary_url:
        candidates.append(primary_url)
    search_urls = search_evidence.get("search_urls") or {}
    if isinstance(search_urls, dict):
        for value in search_urls.values():
            url = str(value or "").strip()
            if url and url not in candidates:
                candidates.append(url)
    search_url = str(search_evidence.get("search_url") or "").strip()
    if search_url and search_url not in candidates:
        candidates.append(search_url)
    priority_domains = (
        "techcrunch.com",
        "cnet.com",
        "thanhnien.vn",
        "vnexpress.net",
        "bbc.com",
    )
    candidates.sort(
        key=lambda url: next((index for index, domain in enumerate(priority_domains) if domain in url), len(priority_domains))
    )
    return candidates


def build_search_tool_request(message: str) -> ToolActionRequest:
    query = refine_news_search_query(sanitize_search_query(message))
    normalized = " ".join(str(query or "").strip().lower().split())
    action = "search_news"
    source = "techcrunch" if (" ai" in f" {normalized} " or normalized.startswith("ai ")) else "vnexpress"
    if "search web" in normalized or "tim web" in normalized or "tìm web" in normalized:
        action = "search_web"
        source = "duckduckgo"
    return ToolActionRequest(
        adapter_name="web_search",
        action=action,
        target=str(query or message or "").strip(),
        parameters={"source": source},
        policy_approved=True,
        timeout_seconds=45,
    )


def build_search_tool_request_from_route(route: WebRouteEnvelope, message: str) -> ToolActionRequest:
    route_query = str((route.arguments or {}).get("query") or "").strip()
    route_source = str((route.arguments or {}).get("preferred_source") or "").strip()
    query = route_query or sanitize_search_query(message)
    request = build_search_tool_request(query or message)
    if route_source:
        parameters = dict(request.parameters or {})
        parameters["source"] = route_source
        request.parameters = parameters
    return request