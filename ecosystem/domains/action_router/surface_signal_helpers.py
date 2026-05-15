from __future__ import annotations

from typing import Any

from ecosystem.domains.desktop import DesktopActionPlan
from ecosystem.domains.desktop.desktop_route_contract import plan_desktop_route
from ecosystem.domains.office import classify_office_handler_family, matches_office_turn
from ecosystem.domains.web import NavigationMemory, matches_web_turn

from .chain_detector import detect_workflow_chain
from .entry_router import classify_entry_module
from .preflight_lite import build_preflight_lite


def office_handler_family_from_route(route_envelope: dict[str, Any], balder_plan: dict[str, Any], message: str) -> str:
    group = str(route_envelope.get("capability_group") or balder_plan.get("capability_group") or "").strip().lower()
    endpoint = str(route_envelope.get("endpoint") or balder_plan.get("endpoint") or "").strip().lower()
    if "email" in group or ".email" in endpoint or endpoint.startswith("email."):
        return "office_email"
    if "calendar" in group or "meeting_prep" in endpoint or endpoint.startswith("calendar."):
        return "office_calendar"
    if "reminder" in group or endpoint.startswith("reminder."):
        return "office_reminder"
    if "drive" in group or "document" in group or "drive" in endpoint or "document" in endpoint:
        return "office_drive"
    if "workflow" in group:
        return "office_general"
    return classify_office_handler_family(message)


def detect_action_workflow_steps(
    message: str,
    *,
    settings,
    prior_turns: list[dict[str, Any]],
    navigation_memory: NavigationMemory,
    is_confirmation_only,
) -> list[str]:
    steps = detect_workflow_chain(message)
    if len(steps) < 2:
        return []

    action_surfaces: list[str] = []
    for step in steps:
        if matches_office_turn(step, prior_turns=prior_turns, is_confirmation_only=is_confirmation_only):
            action_surfaces.append("office")
            continue
        if matches_web_turn(step, navigation_memory):
            action_surfaces.append("web")
            continue
        try:
            desktop_step = plan_desktop_route(step, settings=settings).plan
        except Exception:
            desktop_step = DesktopActionPlan()
        if getattr(desktop_step, "matched", False):
            action_surfaces.append("desktop")
            continue
        step_preflight = build_preflight_lite(
            message=step,
            prior_turns=prior_turns,
            desktop_pending_reply=False,
            is_confirmation_only=is_confirmation_only,
        )
        step_entry = classify_entry_module(
            step,
            preflight=step_preflight,
            office_matched=False,
            web_matched=False,
            desktop_plan_matched=False,
        )
        if step_entry.entry_module == "lab":
            action_surfaces.append("lab")

    if len(action_surfaces) < 2:
        return []
    if not any(surface in {"office", "desktop", "lab"} for surface in action_surfaces):
        return []
    return steps