from __future__ import annotations

from dataclasses import asdict, dataclass

from ecosystem.domains.desktop_control.desktop_actions import DesktopActionPlan, route_desktop_action


@dataclass(frozen=True)
class DesktopRouteEnvelope:
    endpoint: str
    plan: DesktopActionPlan
    confidence: float
    routing_source: str = "desktop_route_contract"

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["plan"] = dict(payload.get("plan") or {})
        return payload


_INTENT_ENDPOINTS = {
    "open_url": "desktop.browser.open_url",
    "browser_observe": "desktop.browser.observe",
    "focus_window": "desktop.window.focus",
    "window_focus": "desktop.window.focus",
    "desktop_type": "desktop.input.type",
    "desktop_click": "desktop.input.click",
    "open_folder": "desktop.files.open_folder",
    "open_file": "desktop.files.open_file",
    "ide_open": "desktop.ide.open",
    "registration_action": "desktop.system.registration",
}


def plan_desktop_route(message: str, *, settings=None) -> DesktopRouteEnvelope:
    plan = route_desktop_action(message, settings=settings)
    if not plan.matched:
        return DesktopRouteEnvelope(endpoint="desktop.no_match", plan=plan, confidence=0.0)
    endpoint = _INTENT_ENDPOINTS.get(str(plan.intent or "").strip().lower(), "desktop.tool.execute")
    confidence = 0.92 if endpoint != "desktop.tool.execute" else 0.8
    return DesktopRouteEnvelope(endpoint=endpoint, plan=plan, confidence=confidence)