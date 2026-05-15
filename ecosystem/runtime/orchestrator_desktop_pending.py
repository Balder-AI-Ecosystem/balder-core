"""Desktop tool confirmation pending state parsed from chat turns (G2 split from orchestrator)."""

from __future__ import annotations

from typing import Any

from ecosystem.domains.desktop import DesktopActionPlan
from ecosystem.runtime.kernel_router import _is_confirmation_only, _normalize_for_control
from ecosystem.runtime.orchestrator_markers import DESKTOP_CANCEL_REPLIES, DESKTOP_CONFIRM_REPLIES


def _latest_desktop_pending_action(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(turns, list):
        return None
    for item in reversed(turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict):
            continue
        pending = meta.get("pending_action")
        if not isinstance(pending, dict):
            continue
        if str(pending.get("control_mode") or "").strip() != "desktop":
            continue
        if str(pending.get("action") or "").strip() != "desktop_tool_confirmation":
            continue
        return dict(pending)
    return None


def _build_desktop_plan_from_pending(pending: dict[str, Any]) -> DesktopActionPlan:
    return DesktopActionPlan(
        matched=True,
        intent=str(pending.get("intent") or "").strip() or "desktop_action",
        adapter_name=str(pending.get("adapter_name") or "").strip() or None,
        action=str(pending.get("tool_action") or "").strip() or None,
        target=pending.get("target"),
        parameters=dict(pending.get("parameters") or {}),
        summary=str(pending.get("summary") or "").strip(),
        canonical_target=str(pending.get("canonical_target") or "").strip(),
        auto_execute=False,
        subject=str(pending.get("subject") or "").strip(),
    )


def _is_desktop_cancel_reply(message: str) -> bool:
    normalized = _normalize_for_control(message)
    return normalized in DESKTOP_CANCEL_REPLIES


def _is_desktop_confirm_reply(message: str) -> bool:
    normalized = _normalize_for_control(message)
    return normalized in DESKTOP_CONFIRM_REPLIES or _is_confirmation_only(message)
