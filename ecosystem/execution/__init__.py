"""Minimal execution helpers."""

from ecosystem.execution.browser_module import BrowserAutomationModule
from ecosystem.execution.browser_extension import BrowserExtensionBridge
from ecosystem.execution.desktop_actions import DesktopActionPlan, route_desktop_action
from ecosystem.execution.gui_broker import GuiBrokerClient, GuiBrokerService
from ecosystem.execution.module import ExecutionLabModule
from ecosystem.execution.software_tools import ToolActionManager, ToolActionRequest
from ecosystem.execution.vision_inspector import ScreenshotVisionInspector

__all__ = [
    "BrowserAutomationModule",
    "BrowserExtensionBridge",
    "DesktopActionPlan",
    "ExecutionLabModule",
    "GuiBrokerClient",
    "GuiBrokerService",
    "ScreenshotVisionInspector",
    "ToolActionManager",
    "ToolActionRequest",
    "route_desktop_action",
]
