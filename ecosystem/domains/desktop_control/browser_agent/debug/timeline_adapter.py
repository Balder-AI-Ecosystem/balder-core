from __future__ import annotations

from typing import Any

from .trace_logger import TraceEvent, TraceStage


def _infer_stage(step: dict[str, Any]) -> TraceStage:
    action = str(step.get("action") or "").lower()
    step_type = str(step.get("type") or "").lower()
    if action in {"observe_page", "observe"} or step_type == "observation":
        return "OBSERVE"
    if action in {"resolve", "locate", "rank"} or step_type == "resolve":
        return "RESOLVE"
    if action in {"verify", "assert"} or step_type == "verify":
        return "VERIFY"
    if action in {"recover", "retry"} or step_type == "recover":
        return "RECOVER"
    return "EXECUTE"


def map_tool_timeline_to_trace_events(timeline: list[dict[str, Any]] | None) -> list[TraceEvent]:
    """Map legacy ToolActionManager timeline steps to browser-agent trace events."""

    out: list[TraceEvent] = []
    if not timeline:
        return out
    for idx, step in enumerate(timeline, start=1):
        stage = _infer_stage(step)
        name = str(step.get("action") or step.get("type") or "step")
        label = str(step.get("label") or "")
        detail = str(step.get("detail") or "")
        status = str(step.get("status") or "")
        tail = " ".join(p for p in (label, detail, status) if p).strip()
        evidence = {
            "timeline_index": idx,
            "status": status,
            "evidence": dict(step.get("evidence") or {}),
        }
        out.append(
            TraceEvent(
                seq=idx,
                stage=stage,
                name=name,
                detail=tail,
                evidence=evidence,
            )
        )
    return out
