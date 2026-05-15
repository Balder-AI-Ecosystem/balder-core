"""Desktop Control domain facade."""

from __future__ import annotations

from .browser_debug import BrowserDebugBridge
from .browser_extension import BrowserExtensionBridge
from .browser_module import BrowserAutomationModule
from .browser_agent import (
    BrowserAction,
    BrowserActionTarget,
    BrowserFailureReport,
    BrowserNavigationState,
    BrowserPageState,
    BrowserTraceLogger,
    TraceEvent,
    browser_agent_dashboard_attachment,
    choose_execution_lane,
    format_flow_for_viewer,
    map_tool_timeline_to_trace_events,
)
from .desktop_actions import DesktopActionPlan, route_desktop_action
from .gui_broker import GuiBrokerClient, GuiBrokerService
from .software_tool_models import ToolActionRequest
from .vision_inspector import ScreenshotVisionInspector

__all__ = [
    "BrowserAction",
    "BrowserActionTarget",
    "BrowserAutomationModule",
    "BrowserDebugBridge",
    "BrowserExtensionBridge",
    "BrowserFailureReport",
    "BrowserNavigationState",
    "BrowserPageState",
    "BrowserTraceLogger",
    "DesktopActionPlan",
    "GuiBrokerClient",
    "GuiBrokerService",
    "GuiToolAdapter",
    "ScreenshotVisionInspector",
    "ToolActionManager",
    "ToolActionRequest",
    "TraceEvent",
    "browser_agent_dashboard_attachment",
    "choose_execution_lane",
    "format_flow_for_viewer",
    "map_tool_timeline_to_trace_events",
    "route_desktop_action",
]


def __getattr__(name: str):
    if name in {"GuiToolAdapter", "ToolActionManager"}:
        from .software_tools import GuiToolAdapter, ToolActionManager

        exports = {
            "GuiToolAdapter": GuiToolAdapter,
            "ToolActionManager": ToolActionManager,
        }
        return exports[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
