from __future__ import annotations

import re
import unicodedata
from typing import Any

from ecosystem.domains.memory.navigation import NavigationMemory
from ecosystem.kernel.utils.text import normalize_compact_text as _normalize_surface_text

_WEB_ENTERTAINMENT_MARKERS = (
    "youtube",
    "anime",
    "phim",
    "hoat hinh",
    "movie",
)

_WEB_SHOPPING_MARKERS = (
    "mua",
    "shopping",
    "shop",
    "shopee",
    "lazada",
    "tiki",
    "gia",
    "giá",
    "don hang",
    "đơn hàng",
)

_WEB_SEARCH_MARKERS = (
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
    "tim kiem",
    "tìm kiếm",
    "tim tren mang",
    "tren mang",
    "bai viet moi nhat",
    "agent stagnation",
    "vong lap vo han",
    "search",
    "news",
    "latest",
)

_WEB_WORKFLOW_CONTEXT_MARKERS = (
    "http://",
    "https://",
    "browser",
    "trinh duyet",
    "web",
    "website",
    "site",
    "url",
    "link",
    "page",
    "trang",
    "tab",
    "facebook",
    "instagram",
    "tiktok",
    "youtube",
    "google",
    "gmail",
    "drive",
    "docs",
    "duckduckgo",
)

_WEB_WORKFLOW_ACTION_MARKERS = (
    "click",
    "bam",
    "an vao",
    "dien",
    "nhap",
    "doc trang",
    "read page",
    "tom tat trang",
    "summarize page",
    "search",
    "tim kiem",
)


def _facebook_or_fb_url_browser_intent(normalized: str) -> bool:
    """Facebook in-app search / page lookup is web-lane work (not plain chat)."""
    if not normalized:
        return False
    if "facebook.com" not in normalized and "facebook" not in normalized and "fb.com" not in normalized:
        return False
    padded = f" {normalized} "
    intent_markers = (
        " tim ",
        " tìm ",
        "page",
        " mo ",
        " mở ",
        "trang",
        "search",
        " ket qua ",
        " kết quả ",
        " tim kiem ",
        " tìm kiếm ",
        " tren facebook",
        " trên facebook",
        " tu facebook",
        " từ facebook",
        " mo trang",
        " mở trang",
        "vua mo",
        "vừa mở",
        "vua mở",
    )
    return any(marker in padded or marker in normalized for marker in intent_markers)


def _looks_like_social_lookup(normalized: str) -> bool:
    if not normalized:
        return False
    if not any(marker in normalized for marker in ("facebook", "facebook.com", "fb.com", "instagram", "tiktok")):
        return False
    social_targets = ("group", "page", "profile", "post", "bai viet", "bài viết")
    social_actions = (
        "tim",
        "tìm",
        "doc",
        "đọc",
        "check",
        "xem",
        "thong tin",
        "thông tin",
        "vao",
        "vào",
    )
    return any(marker in normalized for marker in social_targets) and any(marker in normalized for marker in social_actions)


def matches_web_turn(message: str, navigation_memory: NavigationMemory) -> bool:
    normalized = _normalize_surface_text(message)
    if any(marker in normalized for marker in _WEB_SEARCH_MARKERS):
        return True
    tokens = _surface_tokens(message)
    if "tin" in tokens and ("nay" in tokens or "news" in tokens or "latest" in tokens or "search" in tokens or "ai" in tokens):
        return True
    if "search" in tokens or ("tim" in tokens and "kiem" in tokens):
        return True
    if navigation_memory.parse_save_request(message) is not None:
        return True
    if navigation_memory.parse_preferred_site_save_request(message) is not None:
        return True
    workflow_clauses = navigation_memory.parse_workflow_clauses(message)
    if workflow_clauses is not None and navigation_workflow_has_web_evidence(message, workflow_clauses):
        return True
    if navigation_memory.parse_interaction_request(message) is not None:
        return True
    if navigation_memory.parse_read_request(message) is not None:
        return True
    if _facebook_or_fb_url_browser_intent(normalized):
        return True
    return False


def classify_web_bucket(message: str) -> str:
    normalized = _normalize_surface_text(message)
    if any(marker in normalized for marker in _WEB_SHOPPING_MARKERS):
        return "shopping"
    if _looks_like_social_lookup(normalized) or _facebook_or_fb_url_browser_intent(normalized):
        return "work"
    if any(marker in normalized for marker in _WEB_ENTERTAINMENT_MARKERS):
        return "entertainment"
    return "work"


def classify_web_handler_family(message: str) -> str:
    bucket = classify_web_bucket(message)
    return f"web_{bucket}"


def navigation_workflow_has_web_evidence(message: str, clauses: tuple[str, ...] | None = None) -> bool:
    """Return true only when a multi-step workflow is visibly browser/web scoped."""
    normalized = _fold_surface_text(message)
    if any(marker in normalized for marker in _WEB_WORKFLOW_CONTEXT_MARKERS):
        return True
    if any(marker in normalized for marker in _WEB_WORKFLOW_ACTION_MARKERS):
        return True

    for clause in clauses or ():
        folded_clause = _fold_surface_text(clause)
        if any(marker in folded_clause for marker in _WEB_WORKFLOW_CONTEXT_MARKERS):
            return True
        if any(marker in folded_clause for marker in _WEB_WORKFLOW_ACTION_MARKERS):
            return True
    return False


def _surface_tokens(value: Any) -> list[str]:
    normalized = _normalize_surface_text(value)
    return [token for token in re.sub(r"[^0-9a-z]+", " ", normalized).split() if token]


def _fold_surface_text(value: Any) -> str:
    lowered = str(value or "").strip().lower()
    folded = unicodedata.normalize("NFKD", lowered)
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return " ".join(plain.split())
