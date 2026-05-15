from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from uuid import uuid4

_trace_context: ContextVar[dict[str, Any] | None] = ContextVar("jarvis_trace_context", default=None)
_span_context: ContextVar[list[dict[str, Any]]] = ContextVar("jarvis_span_context", default=[])

_graph_monitor_singleton = None


def _get_graph_runtime_monitor():
    """Lazy bind to avoid import cycles during package initialization."""
    global _graph_monitor_singleton
    if _graph_monitor_singleton is None:
        from ecosystem.intelligence.graph.runtime_graph import GraphRuntimeMonitor

        _graph_monitor_singleton = GraphRuntimeMonitor()
    return _graph_monitor_singleton


def generate_trace_id(prefix: str = "trace") -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def current_trace_context() -> dict[str, Any]:
    trace_ctx = _trace_context.get() or {}
    spans = _span_context.get() or []
    current_span = spans[-1] if spans else {}
    payload: dict[str, Any] = {}
    if trace_ctx.get("trace_id"):
        payload["trace_id"] = trace_ctx["trace_id"]
        payload["flow_id"] = trace_ctx.get("flow_id")
        payload["trace_kind"] = trace_ctx.get("trace_kind")
    if current_span.get("span_id"):
        payload["span_id"] = current_span["span_id"]
        payload["parent_span_id"] = current_span.get("parent_span_id")
        payload["node_id"] = current_span.get("node_id")
    return payload


def update_trace_metadata(*, flow_id: str | None = None, metadata: dict[str, Any] | None = None) -> str | None:
    trace_ctx = _trace_context.get()
    if not trace_ctx:
        return None
    if flow_id:
        trace_ctx["flow_id"] = flow_id
    if metadata:
        merged = trace_ctx.setdefault("metadata", {})
        merged.update(metadata)
    _get_graph_runtime_monitor().update_trace(
        trace_id=trace_ctx["trace_id"],
        flow_id=trace_ctx.get("flow_id"),
        metadata=trace_ctx.get("metadata", {}),
    )
    return trace_ctx.get("trace_id")


def complete_current_trace(*, status: str, message: str | None = None) -> None:
    trace_ctx = _trace_context.get()
    if not trace_ctx or not trace_ctx.get("trace_id"):
        return
    _get_graph_runtime_monitor().complete_trace(
        trace_id=trace_ctx["trace_id"],
        status=status,
        message=message,
    )


def _trace_requires_completion(trace_id: str) -> bool:
    snapshot = _get_graph_runtime_monitor().snapshot()
    if snapshot.get("active_trace_id") == trace_id:
        return True
    for trace in snapshot.get("recent_traces", []):
        if trace.get("trace_id") == trace_id:
            return str(trace.get("status") or "") == "running"
    return False


@contextmanager
def trace_scope(
    *,
    trace_id: str | None = None,
    flow_id: str | None = None,
    trace_kind: str = "request",
    metadata: dict[str, Any] | None = None,
):
    current = _trace_context.get()
    resolved_trace_id = trace_id or (current.get("trace_id") if current else None) or generate_trace_id(trace_kind)
    owns_trace = not current or current.get("trace_id") != resolved_trace_id
    trace_payload = {
        "trace_id": resolved_trace_id,
        "flow_id": flow_id or (current.get("flow_id") if current else None) or "generic",
        "trace_kind": trace_kind or (current.get("trace_kind") if current else None) or "request",
        "metadata": dict(current.get("metadata", {})) if current else {},
    }
    if metadata:
        trace_payload["metadata"].update(metadata)
    _get_graph_runtime_monitor().start_trace(
        trace_id=resolved_trace_id,
        flow_id=trace_payload["flow_id"],
        trace_kind=trace_payload["trace_kind"],
        metadata=trace_payload["metadata"],
    )
    token = _trace_context.set(trace_payload)
    try:
        yield trace_payload
    except Exception as exc:
        if owns_trace and _trace_requires_completion(resolved_trace_id):
            complete_current_trace(status="error", message=str(exc) or exc.__class__.__name__)
        raise
    finally:
        if owns_trace and _trace_requires_completion(resolved_trace_id):
            complete_current_trace(status="completed")
        _trace_context.reset(token)


@contextmanager
def trace_span(node_id: str, *, label: str | None = None, metadata: dict[str, Any] | None = None):
    trace_ctx = _trace_context.get()
    if not trace_ctx or not trace_ctx.get("trace_id"):
        yield None
        return

    stack = list(_span_context.get() or [])
    parent_span_id = stack[-1]["span_id"] if stack else None
    span_payload = {
        "span_id": uuid4().hex[:12],
        "parent_span_id": parent_span_id,
        "node_id": node_id,
        "label": label or node_id.replace("_", " ").title(),
        "metadata": metadata or {},
    }
    token = _span_context.set(stack + [span_payload])
    _get_graph_runtime_monitor().update_trace(
        trace_id=trace_ctx["trace_id"],
        flow_id=trace_ctx.get("flow_id"),
        metadata=trace_ctx.get("metadata", {}),
    )
    try:
        yield span_payload["span_id"]
    finally:
        _span_context.reset(token)
