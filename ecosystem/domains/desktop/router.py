from __future__ import annotations

from ecosystem.domains.desktop_control.desktop_actions import DesktopActionPlan, route_desktop_action
from ecosystem.kernel.utils.text import normalize_compact_text as _normalize_surface_text

_DESKTOP_ENTERTAINMENT_MARKERS = (
    "nhac",
    "nghe nhac",
    "music",
    "spotify",
    "vlc",
    "video",
    "xem phim",
    "movie",
    "media",
)

_DESKTOP_WORK_MARKERS = (
    "cursor",
    "vscode",
    "vs code",
    "visual studio code",
    "pycharm",
    "visual studio",
    "ide",
    "terminal",
    "folder",
    "thu muc",
    "file",
    "tep",
    "tep tin",
)


def classify_desktop_bucket(message: str, desktop_plan: DesktopActionPlan | None = None) -> str:
    normalized = _normalize_surface_text(
        " ".join(
            part
            for part in (
                message,
                getattr(desktop_plan, "summary", ""),
                getattr(desktop_plan, "subject", ""),
                getattr(desktop_plan, "canonical_target", ""),
            )
            if str(part or "").strip()
        )
    )
    if any(marker in normalized for marker in _DESKTOP_ENTERTAINMENT_MARKERS):
        return "entertainment"
    if any(marker in normalized for marker in _DESKTOP_WORK_MARKERS):
        return "work"
    return "work"


def classify_desktop_handler_family(message: str, desktop_plan: DesktopActionPlan | None = None) -> str:
    bucket = classify_desktop_bucket(message, desktop_plan)
    return f"desktop_{bucket}"
