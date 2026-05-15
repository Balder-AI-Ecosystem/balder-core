from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RouteSignalBundle:
    message: str
    mode_override: str = "auto"
    entry: dict[str, Any] = field(default_factory=dict)
    preflight: dict[str, Any] = field(default_factory=dict)
    balder: dict[str, Any] = field(default_factory=dict)
    workflow: list[str] = field(default_factory=list)
    self_repair: dict[str, Any] = field(default_factory=dict)
    desktop: dict[str, Any] = field(default_factory=dict)
    route_envelope: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RouteDecision:
    turn_kind: str = "chat"
    action_surface: str = "chat"
    domain_bucket: str = "general"
    handler_family: str = "general_chat"
    routing_source: str = "default_chat"
    matched: bool = False
    workflow_steps: list[str] = field(default_factory=list)
    route_envelope: dict[str, Any] = field(default_factory=dict)


def reduce_route(
    bundle: RouteSignalBundle,
    *,
    office_handler_family,
    web_bucket,
    web_handler_family,
) -> RouteDecision:
    mode_override = _normalize_mode_override(bundle.mode_override)
    envelope = dict(bundle.route_envelope or {})
    balder = dict(bundle.balder or {})
    message = str(bundle.message or "")

    if mode_override == "chat":
        return RouteDecision(routing_source="manual_chat_mode", route_envelope=envelope)

    override_surface = str((bundle.self_repair or {}).get("expected_action_surface") or "").strip().lower()
    if override_surface:
        return _decision_from_surface_hint(
            override_surface,
            message=message,
            routing_source="router_self_repair_override",
            envelope=envelope,
            office_handler_family=office_handler_family,
            web_bucket=web_bucket,
            web_handler_family=web_handler_family,
        )

    surface = str(envelope.get("action_surface") or "").strip().lower()
    routing_source = str(
        envelope.get("routing_source")
        or balder.get("reason")
        or balder.get("routing_source")
        or "route_envelope"
    )

    if surface == "blocked":
        return RouteDecision(
            turn_kind="action",
            action_surface="blocked",
            domain_bucket="blocked",
            handler_family="route_blocked",
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "workflow":
        return RouteDecision(
            turn_kind="action",
            action_surface="workflow",
            domain_bucket="workflow_chain",
            handler_family="multi_step_workflow",
            routing_source=routing_source,
            matched=True,
            workflow_steps=list(bundle.workflow or []),
            route_envelope=envelope,
        )
    if surface == "chat":
        return RouteDecision(routing_source=routing_source, route_envelope=envelope)
    if surface == "office":
        return RouteDecision(
            turn_kind="action",
            action_surface="office",
            domain_bucket="work",
            handler_family=office_handler_family(envelope, balder, message),
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "web":
        return RouteDecision(
            turn_kind="action",
            action_surface="web",
            domain_bucket=web_bucket(message),
            handler_family=web_handler_family(message),
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "desktop":
        desktop = dict(bundle.desktop or {})
        return RouteDecision(
            turn_kind="action",
            action_surface="desktop",
            domain_bucket=str(desktop.get("domain_bucket") or "work"),
            handler_family=str(desktop.get("handler_family") or "desktop_work"),
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "lab":
        return RouteDecision(
            turn_kind="action",
            action_surface="lab",
            domain_bucket="engineering",
            handler_family="multi_agent_lab",
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    return RouteDecision(route_envelope=envelope)


def _decision_from_surface_hint(
    surface: str,
    *,
    message: str,
    routing_source: str,
    envelope: dict[str, Any],
    office_handler_family,
    web_bucket,
    web_handler_family,
) -> RouteDecision:
    if surface == "office":
        return RouteDecision(
            turn_kind="action",
            action_surface="office",
            domain_bucket="work",
            handler_family=office_handler_family(envelope, {}, message),
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "web":
        return RouteDecision(
            turn_kind="action",
            action_surface="web",
            domain_bucket=web_bucket(message),
            handler_family=web_handler_family(message),
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "desktop":
        return RouteDecision(
            turn_kind="action",
            action_surface="desktop",
            domain_bucket="work",
            handler_family="desktop_work",
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    if surface == "lab":
        return RouteDecision(
            turn_kind="action",
            action_surface="lab",
            domain_bucket="engineering",
            handler_family="multi_agent_lab",
            routing_source=routing_source,
            matched=True,
            route_envelope=envelope,
        )
    return RouteDecision(routing_source=routing_source, route_envelope=envelope)


def _normalize_mode_override(value: str | None) -> str:
    normalized = str(value or "auto").strip().lower()
    if normalized in {"chat", "actions"}:
        return normalized
    return "auto"
