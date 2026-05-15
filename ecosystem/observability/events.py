import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config.settings import get_settings
from ecosystem.observability.tracing import current_trace_context


_callbacks = []
_graph_monitor = None
_events_logger = logging.getLogger(__name__)


def _get_graph_runtime_monitor():
    """Lazy bind to avoid import cycles (channels → events → graph → channels)."""
    global _graph_monitor
    if _graph_monitor is None:
        from ecosystem.intelligence.graph.runtime_graph import GraphRuntimeMonitor

        _graph_monitor = GraphRuntimeMonitor()
    return _graph_monitor
_STEP_META: dict[str, dict[str, str]] = {
    "ANALYSIS": {"label": "Intent Analysis", "lane": "core"},
    "ACTION_ROUTER": {"label": "Action Surface Router", "lane": "core"},
    "RECOVERY": {"label": "Knowledge Recovery", "lane": "knowledge"},
    "REASONING": {"label": "Reasoning", "lane": "core"},
    "GATE": {"label": "Control Gate", "lane": "core"},
    "SELF_MODEL": {"label": "Self Model", "lane": "self"},
    "DESKTOP_ACTION": {"label": "Desktop Action", "lane": "desktop"},
    "WEB_SEARCH": {"label": "Web Search", "lane": "web"},
    "WEB_CRAWLER": {"label": "Web Crawler", "lane": "web"},
    "NAVIGATION_WORKFLOW": {"label": "Navigation Workflow", "lane": "web"},
    "NAVIGATION_INTERACTION": {"label": "Navigation Interaction", "lane": "web"},
    "NAVIGATION_BROWSER_SESSION": {"label": "Browser Session", "lane": "web"},
    "NAVIGATION_FETCH": {"label": "Web Fetch", "lane": "web"},
    "RUNTIME_COMPUTE_PROFILE": {"label": "Runtime Compute", "lane": "autonomy"},
    "RUNTIME_PREFLIGHT": {"label": "Runtime Preflight", "lane": "autonomy"},
    "WATCHDOG_ALERT": {"label": "Runtime Watchdog", "lane": "autonomy"},
    "LAB_RUNTIME_STATUS": {"label": "LAB Runtime", "lane": "autonomy"},
    "SELF_AUDIT": {"label": "Self Audit", "lane": "autonomy"},
    "METHOD_REGISTRY": {"label": "Method Registry", "lane": "research"},
    "RESEARCH_PULSE": {"label": "Research Pulse", "lane": "research"},
    "AUTONOMY_SELF_UPGRADE": {"label": "Safe Self Upgrade", "lane": "autonomy"},
    "AUTONOMY_RESEARCH_MODE": {"label": "Research Mode", "lane": "autonomy"},
    "SELF_UPGRADE_START": {"label": "Upgrade Start", "lane": "autonomy"},
    "SELF_UPGRADE_TEST": {"label": "Upgrade Validation", "lane": "evaluation"},
    "SELF_UPGRADE_COMPARE": {"label": "Upgrade Compare", "lane": "evaluation"},
    "SELF_UPGRADE_PROMOTION": {"label": "Promotion Gate", "lane": "evaluation"},
    "EVALUATION": {"label": "Evaluation", "lane": "evaluation"},
    "EVAL_GOVERNANCE": {"label": "Governance", "lane": "evaluation"},
    "CHANNEL_GATEWAY_TELEGRAM": {"label": "Telegram Gateway", "lane": "channels"},
    "CHANNEL_GATEWAY_ZALO": {"label": "Zalo Gateway", "lane": "channels"},
    "OFFICE_ASSISTANT": {"label": "Office Assistant", "lane": "office"},
    "OFFICE_EMAIL_TRIAGE": {"label": "Email Triage", "lane": "office"},
    "OFFICE_DRIVE_SUMMARY": {"label": "Drive Summary", "lane": "office"},
    "OFFICE_EMAIL_STATS": {"label": "Email Stats", "lane": "office"},
    "OFFICE_CALENDAR_AGENDA": {"label": "Calendar Agenda", "lane": "office"},
    "OFFICE_MEETING_PREP": {"label": "Meeting Prep", "lane": "office"},
    "OFFICE_SEND_TEST_EMAIL": {"label": "Send Test Email", "lane": "office"},
    "OFFICE_DRAFT_REPLY": {"label": "Draft Reply", "lane": "office"},
    "OFFICE_SEND_EMAIL": {"label": "Send Email", "lane": "office"},
    "OFFICE_DAILY_BRIEF": {"label": "Daily Brief", "lane": "office"},
    "OFFICE_CREATE_CALENDAR_EVENT": {"label": "Create Calendar Event", "lane": "office"},
    "OFFICE_CREATE_REMINDER": {"label": "Create Reminder", "lane": "office"},
    "VOICE_PIPELINE": {"label": "Voice Pipeline", "lane": "voice"},
}


def register_callback(callback_func):
    if callback_func not in _callbacks:
        _callbacks.append(callback_func)


_MAX_EVENTS_FILE_BYTES = 50 * 1024 * 1024  # 50 MB


def _rotate_events_log_if_needed(log_path: Path) -> None:
    try:
        if log_path.exists() and log_path.stat().st_size >= _MAX_EVENTS_FILE_BYTES:
            backup = log_path.with_name("events.1.jsonl")
            if backup.exists():
                backup.unlink()
            log_path.rename(backup)
    except OSError:
        pass


def _handle_async_callback_completion(task: asyncio.Task, callback: Any) -> None:
    if task.cancelled():
        return
    try:
        exc = task.exception()
    except Exception as error:
        _events_logger.warning(
            "events: async callback %r completion inspection failed: %s",
            callback,
            error,
            exc_info=True,
        )
        return
    if exc is not None:
        _events_logger.warning("events: async callback %r raised: %s", callback, exc, exc_info=True)


def emit_event(kind: str, payload: dict) -> None:
    settings = get_settings()
    trace_fields = current_trace_context()
    event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "payload": payload,
        **trace_fields,
    }
    
    # Broadcast to registered callbacks (e.g. API WebSocket)
    for cb in _callbacks:
        if asyncio.iscoroutinefunction(cb):
            try:
                loop = asyncio.get_running_loop()
                task = loop.create_task(cb(event))
                task.add_done_callback(lambda task, callback=cb: _handle_async_callback_completion(task, callback))
            except RuntimeError:
                # No running event loop in this thread, schedule threadsafe if main event loop exists
                try:
                    asyncio.run(cb(event))
                except Exception as exc:
                    _events_logger.warning(
                        "events: async callback %r raised without running loop: %s",
                        cb,
                        exc,
                        exc_info=True,
                    )
        else:
            try:
                cb(event)
            except Exception as exc:
                _events_logger.warning("events: sync callback %r raised: %s", cb, exc, exc_info=True)

    log_path = settings.logs_dir / "events.jsonl"
    _rotate_events_log_if_needed(log_path)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    try:
        _get_graph_runtime_monitor().record_event(event)
    except Exception:
        pass


def read_recent_events(limit: int = 120) -> list[dict[str, Any]]:
    settings = get_settings()
    path = settings.logs_dir / "events.jsonl"
    if not path.exists():
        return []

    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []

    items: list[dict[str, Any]] = []
    for raw_line in lines[-limit:]:
        if not raw_line.strip():
            continue
        try:
            payload = json.loads(raw_line)
        except json.JSONDecodeError:
            continue
        if _is_tmp_runtime_event(payload):
            continue
        items.append(_normalize_event(payload))
    return items


def _normalize_event(event: dict[str, Any]) -> dict[str, Any]:
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    step = str(payload.get("step") or "").strip().upper()
    return {
        "ts": str(event.get("ts") or ""),
        "kind": str(event.get("kind") or "unknown"),
        "trace_id": event.get("trace_id"),
        "span_id": event.get("span_id"),
        "parent_span_id": event.get("parent_span_id"),
        "node_id": event.get("node_id"),
        "flow_id": event.get("flow_id"),
        "step": step,
        "label": _step_label(step),
        "lane": _step_lane(step, event.get("kind")),
        "turn_kind": _sanitize_text(payload.get("turn_kind") or ""),
        "action_surface": _sanitize_text(payload.get("action_surface") or ""),
        "domain_bucket": _sanitize_text(payload.get("domain_bucket") or ""),
        "handler_family": _sanitize_text(payload.get("handler_family") or ""),
        "routing_source": _sanitize_text(payload.get("routing_source") or ""),
        "message": _sanitize_text(payload.get("message") or ""),
        "payload": payload,
    }


def _step_label(step: str) -> str:
    if step in _STEP_META:
        return _STEP_META[step]["label"]
    return step.replace("_", " ").title() if step else "System Event"


def _step_lane(step: str, kind: Any) -> str:
    if step in _STEP_META:
        return _STEP_META[step]["lane"]
    if kind == "error":
        return "evaluation"
    if kind == "turn_completed":
        return "core"
    if kind == "reasoning_escalation_scored":
        return "core"
    return "system"


def _sanitize_text(text: Any) -> str:
    value = str(text or "").strip()
    return "".join(ch for ch in value if ch == "\n" or ord(ch) >= 32)


def _is_tmp_runtime_event(event: dict[str, Any]) -> bool:
    payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
    for value in payload.values():
        if isinstance(value, str):
            normalized = value.replace("/", "\\").lower()
            if "\\runtime\\tmp\\" in normalized:
                return True
    return False
