from __future__ import annotations

import re
from typing import Any

from ecosystem.kernel.utils.text import normalize_compact_text as _normalize_surface_text

_OFFICE_HINTS = (
    "gmail",
    "calendar",
    "lich",
    "agenda",
    "meeting",
    "hop",
    "cuoc hop",
    "reminder",
    "nhac",
    "drive",
    "docs",
    "tai lieu",
    "bao cao",
    "document",
    "proposal",
    "daily brief",
)

_OFFICE_EMAIL_HINTS = ("email", "mail", "gmail", "reply", "tra loi")
_OFFICE_CALENDAR_HINTS = ("calendar", "lich", "agenda", "meeting", "hop", "cuoc hop")
_OFFICE_DRIVE_HINTS = ("drive", "docs", "tai lieu", "proposal", "bao cao", "document")
_OFFICE_REMINDER_HINTS = ("reminder", "nhac", "deadline", "han chot")


def matches_office_turn(
    message: str,
    *,
    prior_turns: list[dict[str, Any]] | None = None,
    is_confirmation_only=None,
) -> bool:
    normalized = _normalize_surface_text(message)
    if any(hint in normalized for hint in _OFFICE_HINTS):
        return True
    if _standalone_mail_token(normalized):
        if _browser_ui_or_form_fill_context(normalized):
            return False
        return True
    if _office_email_word_hit(normalized):
        if _browser_ui_or_form_fill_context(normalized):
            return False
        return True
    if callable(is_confirmation_only) and is_confirmation_only(message) and has_pending_office_confirmation(prior_turns or []):
        return True
    if normalized.startswith(("xac nhan gui mail", "xac nhan gui email", "xac nhan tao lich", "xac nhan nhac")):
        return True
    return False


def classify_office_handler_family(message: str) -> str:
    normalized = _normalize_surface_text(message)
    if any(hint in normalized for hint in _OFFICE_EMAIL_HINTS):
        return "office_email"
    if any(hint in normalized for hint in _OFFICE_CALENDAR_HINTS):
        return "office_calendar"
    if any(hint in normalized for hint in _OFFICE_DRIVE_HINTS):
        return "office_drive"
    if any(hint in normalized for hint in _OFFICE_REMINDER_HINTS):
        return "office_reminder"
    return "office_general"


def has_pending_office_confirmation(prior_turns: list[dict[str, Any]]) -> bool:
    """True if the last assistant turn left an office action awaiting user confirm/cancel."""
    return _has_pending_office_action(prior_turns)


def _has_pending_office_action(prior_turns: list[dict[str, Any]]) -> bool:
    for item in reversed(prior_turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict):
            continue
        office_action = meta.get("office_action")
        if isinstance(office_action, dict) and str(office_action.get("status") or "").strip() == "needs_confirmation":
            return True
    return False


def _standalone_mail_token(normalized: str) -> bool:
    """Match 'mail' as its own token (not the tail of 'email')."""
    return bool(re.search(r"(?<!e)mail\b", normalized))


def _office_email_word_hit(normalized: str) -> bool:
    return bool(re.search(r"\bemail\b", normalized)) or "e-mail" in normalized


def _browser_ui_or_form_fill_context(normalized: str) -> bool:
    """Avoid treating form labels like 'Email' on social/login UIs as Office email workflows."""
    markers = (
        "facebook",
        "instagram",
        "twitter",
        "linkedin",
        "google.com",
        "trang web",
        "trong tab",
        "dien ",
        "\u0111i\u1ec1n",
        "fill ",
        "click ",
        "select ",
        "press ",
        "observe ",
        "signup",
        "sign up",
        "dang ky",
        "tao tai khoan",
    )
    return any(m in normalized for m in markers)
