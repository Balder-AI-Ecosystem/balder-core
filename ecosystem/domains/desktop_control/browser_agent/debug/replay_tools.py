from __future__ import annotations

from dataclasses import asdict
from typing import Any

from .flow_formatter import format_flow_for_viewer
from .timeline_adapter import map_tool_timeline_to_trace_events
from .trace_logger import default_browser_trace_logger


def _timeline_from_latest_execution(latest_execution: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(latest_execution, dict):
        return []
    output = latest_execution.get("output")
    if not isinstance(output, dict):
        return []
    evidence = output.get("evidence")
    if not isinstance(evidence, dict):
        return []
    timeline = evidence.get("timeline")
    return list(timeline) if isinstance(timeline, list) else []


def _latest_execution_evidence(latest_execution: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(latest_execution, dict):
        return {}
    output = latest_execution.get("output")
    if not isinstance(output, dict):
        return {}
    evidence = output.get("evidence")
    return dict(evidence) if isinstance(evidence, dict) else {}


def browser_agent_dashboard_attachment(
    *,
    latest_execution: dict[str, Any] | None = None,
    include_sample_when_empty: bool = True,
) -> dict[str, Any]:
    """Payload fragment for dashboard: trace lines + serializable events (reads global trace buffer)."""

    timeline = _timeline_from_latest_execution(latest_execution)
    if timeline:
        derived_events = map_tool_timeline_to_trace_events(timeline)
        events = [asdict(event) for event in derived_events]
        lines = format_flow_for_viewer(derived_events)
        evidence = _latest_execution_evidence(latest_execution)
        failure_report = dict(((evidence.get("browser_agent") or {}).get("failure_report")) or {})
        return {
            "replay_lines": lines,
            "events": events,
            "source": "tool_action_manager.timeline",
            "page_state": dict(evidence.get("page_state") or {}),
            "last_target": str(evidence.get("label") or evidence.get("target") or ""),
            "last_action": str((latest_execution or {}).get("action") or ""),
            "last_selector": str(evidence.get("selector") or ""),
            "verification": dict(evidence.get("verification") or {}),
            "recovery": dict(evidence.get("recovery") or {}),
            "recovery_attempts": list(evidence.get("recovery_attempts") or []),
            "failure_report": failure_report,
        }

    logger = default_browser_trace_logger()
    events = logger.to_serializable()
    lines = format_flow_for_viewer(events)
    if not lines and include_sample_when_empty:
        sample = [
            {"seq": 1, "stage": "OBSERVE", "name": "page", "detail": "billing"},
            {"seq": 2, "stage": "RESOLVE", "name": "target", "detail": "invoice_row_april"},
            {"seq": 3, "stage": "EXECUTE", "name": "CLICK", "detail": "download"},
            {"seq": 4, "stage": "VERIFY", "name": "download_started", "detail": "true"},
        ]
        events = sample
        lines = format_flow_for_viewer(sample)
    return {
        "replay_lines": lines,
        "events": events,
        "source": "browser_agent.debug.replay_tools",
        "page_state": {},
        "last_target": "",
        "last_action": "",
        "last_selector": "",
        "verification": {},
        "recovery": {},
        "recovery_attempts": [],
        "failure_report": {},
    }
