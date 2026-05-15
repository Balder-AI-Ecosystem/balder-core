from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ecosystem.domains.desktop import (
    DesktopActionPlan,
    classify_desktop_bucket,
    classify_desktop_handler_family,
)
from ecosystem.domains.desktop.desktop_route_contract import plan_desktop_route
from ecosystem.domains.office import classify_office_handler_family, matches_office_turn
from ecosystem.domains.web import NavigationMemory, classify_web_bucket, classify_web_handler_family, matches_web_turn

from .balder_v5_router import plan_balder_v5_route
from .surface_signal_helpers import detect_action_workflow_steps, office_handler_family_from_route
from .surface_mode_helpers import normalize_mode_override as _normalize_mode_override
from .entry_router import EntryRouterResult, classify_entry_module
from .preflight_lite import PreflightLite, build_preflight_lite
from .reducer import RouteSignalBundle, reduce_route
from .route_envelope import build_route_envelope
from .routing_adaptation import apply_history_bias_to_entry
from .routing_self_repair import lookup_router_surface_override
from .semantic_surface_router import score_surface_semantics


@dataclass(frozen=True)
class TurnSurfaceDecision:
    turn_kind: str = "chat"
    action_surface: str = "chat"
    domain_bucket: str = "general"
    handler_family: str = "general_chat"
    routing_source: str = "default_chat"
    mode_override: str = "auto"
    matched: bool = False
    desktop_plan: DesktopActionPlan = field(default_factory=DesktopActionPlan)
    entry: EntryRouterResult = field(
        default_factory=lambda: EntryRouterResult("general", 0.35, "unset", True)
    )
    preflight: PreflightLite = field(
        default_factory=lambda: PreflightLite(False, False, None)
    )
    workflow_steps: list[str] = field(default_factory=list)
    balder_route_plan: dict[str, Any] = field(default_factory=dict)
    route_envelope: dict[str, Any] = field(default_factory=dict)

    def to_metadata(self) -> dict[str, Any]:
        balder_plan = dict(self.balder_route_plan or {})
        route_envelope = dict(self.route_envelope or {})
        return {
            "turn_kind": self.turn_kind,
            "action_surface": self.action_surface,
            "domain_bucket": self.domain_bucket,
            "handler_family": self.handler_family,
            "routing_source": self.routing_source,
            "mode_override": self.mode_override,
            "entry_module": self.entry.entry_module,
            "entry_confidence": self.entry.confidence,
            "entry_reason": self.entry.reason,
            "entry_fallback": self.entry.fallback,
            "preflight_pending_desktop": self.preflight.pending_desktop_confirm_reply,
            "preflight_pending_office": self.preflight.pending_office_confirmation,
            "preflight_active_workspace_hint": self.preflight.active_workspace_hint,
            "balder_route_plan": balder_plan,
            "balder_intent_class": balder_plan.get("intent_class", ""),
            "balder_capability_group": balder_plan.get("capability_group", ""),
            "balder_endpoint": balder_plan.get("endpoint", ""),
            "route_envelope": route_envelope,
            "route_endpoint": route_envelope.get("endpoint", ""),
            "route_capability_group": route_envelope.get("capability_group", ""),
        }


def route_turn_surface(
    message: str,
    *,
    settings,
    prior_turns: list[dict[str, Any]],
    navigation_memory: NavigationMemory,
    is_confirmation_only,
    desktop_pending_reply: bool = False,
    turn_note: dict[str, Any] | None = None,
    session_id: str | None = None,
    mode_override: str = "auto",
) -> TurnSurfaceDecision:
    """
    Module-first routing (plan): preflight lite → entry module → surface branch.
    Office is evaluated before generic desktop open so email/inbox flows do not
    become browser search (DuckDuckGo) actions.
    """
    normalized_mode_override = _normalize_mode_override(mode_override)
    desktop_route = plan_desktop_route(message, settings=settings)
    desktop_plan = desktop_route.plan
    web_matched = matches_web_turn(message, navigation_memory)
    office_matched = matches_office_turn(message, prior_turns=prior_turns, is_confirmation_only=is_confirmation_only)
    preflight = build_preflight_lite(
        message=message,
        prior_turns=prior_turns,
        turn_note=turn_note,
        desktop_pending_reply=desktop_pending_reply,
        is_confirmation_only=is_confirmation_only,
    )
    entry = classify_entry_module(
        message,
        preflight=preflight,
        office_matched=office_matched,
        web_matched=web_matched,
        desktop_plan_matched=bool(desktop_plan.matched),
    )
    entry = apply_history_bias_to_entry(entry, message, preflight, session_id=session_id)
    workflow_steps = detect_action_workflow_steps(
        message,
        settings=settings,
        prior_turns=prior_turns,
        navigation_memory=navigation_memory,
        is_confirmation_only=is_confirmation_only,
    )
    balder_plan = plan_balder_v5_route(
        message,
        preflight=preflight,
        entry=entry,
        office_matched=office_matched,
        web_matched=web_matched,
        desktop_plan=desktop_plan,
        desktop_pending_reply=desktop_pending_reply,
        workflow_steps=workflow_steps,
        mode_override=normalized_mode_override,
    )
    balder_metadata = balder_plan.to_dict()
    route_envelope = build_route_envelope(message=message, balder_plan=balder_metadata).to_dict()

    override = lookup_router_surface_override(settings.state_dir, message) if hasattr(settings, "state_dir") else None
    decision = reduce_route(
        RouteSignalBundle(
            message=message,
            mode_override=normalized_mode_override,
            entry=entry.__dict__,
            preflight=preflight.__dict__,
            balder=balder_metadata,
            workflow=list(workflow_steps or []),
            self_repair=dict(override or {}),
            desktop={
                "domain_bucket": classify_desktop_bucket(message, desktop_plan),
                "handler_family": classify_desktop_handler_family(message, desktop_plan),
            },
            route_envelope=route_envelope,
        ),
        office_handler_family=office_handler_family_from_route,
        web_bucket=classify_web_bucket,
        web_handler_family=classify_web_handler_family,
    )
    decision_desktop_plan = DesktopActionPlan() if decision.routing_source == "manual_chat_mode" else desktop_plan
    return TurnSurfaceDecision(
        turn_kind=decision.turn_kind,
        action_surface=decision.action_surface,
        domain_bucket=decision.domain_bucket,
        handler_family=decision.handler_family,
        routing_source=decision.routing_source,
        matched=decision.matched,
        desktop_plan=decision_desktop_plan,
        entry=entry,
        preflight=preflight,
        workflow_steps=list(decision.workflow_steps or []),
        balder_route_plan=balder_metadata,
        route_envelope=dict(decision.route_envelope or route_envelope),
        mode_override=normalized_mode_override,
    )
