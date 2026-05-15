from __future__ import annotations

from typing import Any

from .trace_logger import TraceEvent


def format_flow_for_viewer(events: list[TraceEvent | dict[str, Any]]) -> list[str]:
    """Human-readable replay lines for dashboard viewer (not source-of-truth)."""

    lines: list[str] = []
    for raw in events:
        if isinstance(raw, TraceEvent):
            seq = raw.seq
            stage = raw.stage
            name = raw.name
            detail = raw.detail
        else:
            seq = int(raw.get("seq") or 0)
            stage = str(raw.get("stage") or "EXECUTE")
            name = str(raw.get("name") or "")
            detail = str(raw.get("detail") or "")
        label = f"{name} {detail}".strip() or name or stage
        lines.append(f"[{seq:02d}] {stage} {label}".strip())
    return lines


def format_flow_text(events: list[TraceEvent | dict[str, Any]]) -> str:
    return "\n".join(format_flow_for_viewer(events))
