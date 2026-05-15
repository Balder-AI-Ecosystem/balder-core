"""Browser-agent subtree: schemas, sensors, execution, memory (additive to desktop_control)."""

from __future__ import annotations

from .debug.flow_formatter import format_flow_for_viewer
from .debug.replay_tools import browser_agent_dashboard_attachment
from .debug.timeline_adapter import map_tool_timeline_to_trace_events
from .debug.trace_logger import BrowserTraceLogger, TraceEvent
from .schemas.action_schema import BrowserAction, BrowserActionTarget
from .schemas.failure_schema import BrowserFailureReport
from .schemas.page_state_schema import BrowserNavigationState, BrowserPageState
from .schemas.result_schema import BrowserActionResult
from .schemas.session_schema import BrowserAgentSettings, BrowserDomainPolicy, BrowserProfileSettings
from .tool_registry import BROWSER_AGENT_ACTIONS, browser_tool_descriptors, browser_tool_registry_snapshot
from .execution.selection_policy import choose_execution_lane

__all__ = [
    "BROWSER_AGENT_ACTIONS",
    "BrowserAction",
    "BrowserActionResult",
    "BrowserActionTarget",
    "BrowserAgentSettings",
    "BrowserDomainPolicy",
    "BrowserFailureReport",
    "BrowserNavigationState",
    "BrowserPageState",
    "BrowserProfileSettings",
    "BrowserTraceLogger",
    "TraceEvent",
    "browser_agent_dashboard_attachment",
    "browser_tool_descriptors",
    "browser_tool_registry_snapshot",
    "choose_execution_lane",
    "format_flow_for_viewer",
    "map_tool_timeline_to_trace_events",
]
