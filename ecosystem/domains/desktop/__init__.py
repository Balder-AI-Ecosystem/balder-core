"""Desktop domain facade."""

from ecosystem.domains.desktop_control import BrowserAutomationModule, ToolActionManager, ToolActionRequest
from ecosystem.domains.desktop_control.desktop_actions import DesktopActionPlan

from .router import classify_desktop_bucket, classify_desktop_handler_family, route_desktop_action

__all__ = [
    "BrowserAutomationModule",
    "DesktopActionPlan",
    "ToolActionManager",
    "ToolActionRequest",
    "classify_desktop_bucket",
    "classify_desktop_handler_family",
    "route_desktop_action",
]
