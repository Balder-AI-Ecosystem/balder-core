"""Light heuristics for action-vs-talk and cost tier (§7.9, §7.11)."""

from __future__ import annotations

import re

from .routing_taxonomy import ACTION_MODE_PERFORM, ACTION_MODE_TALK, ACTION_MODE_UNKNOWN


_PERFORM_PATTERNS = (
    r"\b(?:mo|mở|open|launch|start|chay|chạy|tim|tìm|search|click|bam|bấm|doc trang|đọc trang|gui|gửi|luu|lưu)\b",
)
_TALK_PATTERNS = (
    r"\b(?:y kien|ý kiến|giai thich|giải thích|ban thay|bạn thay|the nao|thế nào|tai sao|tại sao|co nen|có nên|nghia la|nghĩa là)\b",
)


def infer_primary_action_mode(message: str) -> str:
    raw = str(message or "").strip().lower()
    if not raw:
        return ACTION_MODE_UNKNOWN
    if any(re.search(p, raw, re.IGNORECASE) for p in _PERFORM_PATTERNS):
        return ACTION_MODE_PERFORM
    if any(re.search(p, raw, re.IGNORECASE) for p in _TALK_PATTERNS):
        return ACTION_MODE_TALK
    return ACTION_MODE_UNKNOWN


def infer_routing_cost_tier(*, message: str, intent_complexity: str | None) -> str:
    """fast | standard | deep — advisory only for §7.11."""
    if str(intent_complexity or "").strip().lower() == "high":
        return "deep"
    if len(str(message or "").split()) <= 4 and str(intent_complexity or "").strip().lower() == "low":
        return "fast"
    return "standard"


def summarize_capability_payload(payload: dict) -> dict:
    """Shrink dashboard live-demo tree for ``turn_routing.capability_snapshot``."""
    out: dict = {"wired": True}
    try:
        office = dict(payload.get("office") or {})
        desktop = dict(payload.get("desktop_control") or {})
        browser = dict(desktop.get("browser_automation") or {})
        gui = dict(desktop.get("gui_broker") or {})
        out["office_status"] = str(office.get("status") or "")
        out["browser_automation_status"] = str(browser.get("status") or "")
        out["gui_broker_status"] = str(gui.get("status") or "")
        out["desktop_session_attached"] = gui.get("desktop_session_attached")
    except Exception:
        out["summary_error"] = True
    return out
