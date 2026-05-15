from __future__ import annotations

from ecosystem.domains.desktop import DesktopActionPlan
from ecosystem.kernel.utils.text import normalize_compact_text


def normalize_mode_override(value: str | None) -> str:
    normalized = str(value or "auto").strip().lower()
    if normalized in {"chat", "actions"}:
        return normalized
    return "auto"


def prefer_web_surface(message: str, desktop_plan: DesktopActionPlan) -> bool:
    normalized = normalize_compact_text(message)
    padded = f" {normalized} "
    if any(
        marker in padded
        for marker in (
            " roi ",
            " r\u1ed3i ",
            " click ",
            " dien ",
            " \u0111i\u1ec1n ",
            " tom tat ",
            " \u0111\u1ecdc ",
            " doc ",
        )
    ):
        return True
    intent = str(getattr(desktop_plan, "intent", "") or "").strip().lower()
    if intent in {"focus_window", "open_folder", "open_file", "window_focus", "desktop_type"}:
        return False
    return True