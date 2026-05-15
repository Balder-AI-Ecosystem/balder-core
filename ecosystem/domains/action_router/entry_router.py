from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .preflight_lite import PreflightLite


@dataclass(frozen=True)
class EntryRouterResult:
    """Entry router output (JARVIS_Chat_Architecture_Plan §5)."""

    entry_module: str
    confidence: float
    reason: str
    fallback: bool


_LAB_MARKERS = (
    "benchmark",
    "swe-bench",
    "swe bench",
    "terminal bench",
    "prove out",
    "proveout",
    "soak test",
    "thu nghiem",
    "thu trong lab",
    "chay benchmark",
    "run benchmark",
    "debug trong lab",
    "kiem thu trong lab",
    "experiment",
    "trong lab",
    "lab loop",
    "multi-agent lab",
    "multi agent lab",
    "skill-lab",
    "self-upgrade pipeline",
    "safe self upgrade",
    "scenario detected",
    "scenariospec",
    "promotion gate",
    "tai lai benchmark",
)

_SELF_SYSTEM_MARKERS = (
    "ban la ai",
    "bạn là ai",
    "jarvis la gi",
    "kha nang cua ban",
    "ban co the lam gi",
    "capabilities",
    "trang thai jarvis",
    "health cua runtime",
    "system status",
)

_ENTERTAINMENT_MARKERS = (
    "youtube",
    "spotify",
    "nhac ",
    " nghe nhac",
    "music",
    "phim ",
    "xem phim",
    "netflix",
    "hinh anh",
    "tao anh",
    "image generation",
)

_RESEARCH_MARKERS = (
    "tim hieu ",
    "tìm hiểu ",
    "deep research",
    "so sanh mo hinh",
    "search papers",
    "nghien cuu thi truong",
    "google scholar",
    "tin tuc moi",
    "tin mới",
    "tin ai moi",
    "tin technology moi",
    "tin tech moi",
    "tin web",
    "tim tin",
    "search news",
    "search web",
    "co gi moi ko",
    "co tin moi ko",
    "có tin mới không",
    "có gì mới không",
    "tin mới hôm nay",
    "tin moi hom nay",
    "crawl web",
    "crawl url",
    "extract content",
)


def _norm(text: str) -> str:
    lowered = str(text or "").strip().lower()
    folded = unicodedata.normalize("NFKD", lowered)
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", plain).strip()


def classify_entry_module(
    message: str,
    *,
    preflight: PreflightLite,
    office_matched: bool,
    web_matched: bool,
    desktop_plan_matched: bool,
) -> EntryRouterResult:
    """Pick workspace-first entry module; used for ordering surfaces + observability."""
    n = _norm(message)
    if preflight.pending_desktop_confirm_reply and not office_matched:
        return EntryRouterResult("desktop", 1.0, "pending_desktop_confirm", False)
    if preflight.pending_office_confirmation:
        return EntryRouterResult("office", 1.0, "pending_office_confirm", False)
    if preflight.active_workspace_hint == "lab" and any(m in n for m in _LAB_MARKERS):
        return EntryRouterResult("lab", 0.78, "active_workspace_lab_sticky", False)
    if any(m in n for m in _LAB_MARKERS):
        return EntryRouterResult("lab", 0.72, "lab_lexical", False)
    if any(m in n for m in _SELF_SYSTEM_MARKERS):
        return EntryRouterResult("self_system", 0.55, "self_system_lexical", True)
    if office_matched:
        return EntryRouterResult("office", 0.92, "office_lexical", False)
    if any(m in n for m in _ENTERTAINMENT_MARKERS):
        return EntryRouterResult("entertainment", 0.58, "entertainment_lexical", True)
    if any(m in n for m in _RESEARCH_MARKERS):
        return EntryRouterResult("research", 0.6, "research_lexical", True)
    if desktop_plan_matched:
        return EntryRouterResult("desktop", 0.68, "desktop_plan_matched", False)
    if web_matched:
        return EntryRouterResult("research", 0.52, "web_read_surface", True)
    return EntryRouterResult("general", 0.35, "default_general", True)
