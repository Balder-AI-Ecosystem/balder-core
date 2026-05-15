"""Small evidence/failure helpers for desktop tool adapters (G5 split from software_tools)."""

from __future__ import annotations

from typing import Any

from .browser_agent.planning.recovery_ladder import next_recovery_level, plan_recovery
from .software_tool_constants import DESKTOP_SAFETY_EVENTS


def _with_desktop_safety_event(
    evidence: dict[str, Any] | None,
    *,
    safety_event: str,
) -> dict[str, Any]:
    payload = dict(evidence or {})
    if safety_event in DESKTOP_SAFETY_EVENTS:
        payload["safety_event"] = safety_event
    return payload


def _with_recovery_plan(
    evidence: dict[str, Any] | None,
    *,
    failure_detail: str,
) -> dict[str, Any]:
    payload = dict(evidence or {})
    current_level = payload.get("recovery_level")
    level = next_recovery_level(int(current_level) if str(current_level or "").strip() else None)
    payload["recovery_level"] = level
    payload["recovery"] = plan_recovery(level, failure_detail=failure_detail)
    return payload


def _browser_failure_stage(
    *,
    evidence: dict[str, Any],
    failure_category: str,
) -> str:
    if evidence.get("verification"):
        return "verify"
    if str(evidence.get("safety_event") or "").strip() in {"ambiguous_target", "target_not_visible"}:
        return "resolve"
    if failure_category == "timeout":
        return "execute"
    return "execute"


def _browser_failure_report_category(
    *,
    evidence: dict[str, Any],
    failure_category: str,
    detail: str,
) -> str:
    safety_event = str(evidence.get("safety_event") or "").strip()
    reason = str(evidence.get("reason") or "").strip().lower()
    detail_text = str(detail or "").lower()
    if failure_category == "timeout" or "timeout" in detail_text or "timed out" in detail_text:
        return "timeout"
    if safety_event == "ambiguous_target" or "ambiguous" in reason:
        return "ambiguous_target"
    if safety_event == "target_not_visible":
        return "not_actionable"
    if "popup" in detail_text:
        return "popup_interrupted"
    if "download" in detail_text and "not" in detail_text:
        return "download_not_started"
    return "verification_failed"


def _tool_capability_name(adapter_name: str, action: str) -> str:
    return f"{str(adapter_name or '').strip().lower()}.{str(action or '').strip().lower()}"
