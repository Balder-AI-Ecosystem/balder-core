from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from ecosystem.domains.office.router import has_pending_office_confirmation


@dataclass(frozen=True)
class PreflightLite:
    """Light context before entry routing (JARVIS_Chat_Architecture_Plan §4)."""

    pending_desktop_confirm_reply: bool
    pending_office_confirmation: bool
    active_workspace_hint: str | None


def build_preflight_lite(
    *,
    message: str,
    prior_turns: list[dict[str, Any]],
    turn_note: dict[str, Any] | None,
    desktop_pending_reply: bool,
    is_confirmation_only: Callable[[str], bool] | None,
) -> PreflightLite:
    note = turn_note or {}
    pending_office = False
    if callable(is_confirmation_only) and is_confirmation_only(message):
        pending_office = has_pending_office_confirmation(prior_turns)
    return PreflightLite(
        pending_desktop_confirm_reply=desktop_pending_reply,
        pending_office_confirmation=pending_office,
        active_workspace_hint=_active_workspace_from_turn_note(note),
    )


def _active_workspace_from_turn_note(note: dict[str, Any]) -> str | None:
    mode = str(note.get("last_mode") or "").strip().lower()
    if mode in {"experiment"}:
        return "lab"
    if mode in {"execute"}:
        return "desktop"
    if mode in {"chat"} and str(note.get("open_loop") or "").strip():
        return "general"
    return None
