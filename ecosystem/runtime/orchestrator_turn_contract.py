"""Chat turn ↔ ``TaskRequest`` / ``TaskResult`` mapping (G1 pilot for P1 kernel).

``run_turn`` continues to return the legacy dict. This module is the stable contract
surface for observability, tests, and future API layers."""

from __future__ import annotations

import uuid
from typing import Any

from ecosystem.contracts import TaskRequest, TaskResult

CHAT_TURN_TASK_TYPE = "chat_turn"
CHAT_TURN_CAPABILITY = "ecosystem.runtime.run_turn"
RUNTIME_MODULE_NAME = "ecosystem.runtime"


def new_turn_task_id() -> str:
    return str(uuid.uuid4())


def build_chat_turn_task_request(
    message: str,
    session_id: str | None,
    *,
    task_id: str | None = None,
    trace_id: str | None = None,
) -> TaskRequest:
    tid = task_id or new_turn_task_id()
    preview = (message or "")[:500]
    return TaskRequest(
        task_id=tid,
        task_type=CHAT_TURN_TASK_TYPE,
        capability=CHAT_TURN_CAPABILITY,
        target=(message or "")[:4000] or None,
        parameters={"message_preview": preview},
        priority="normal",
        risk_class="read_only",
        dry_run=False,
        confirmed=True,
        trace_id=trace_id,
        session_id=session_id,
        workflow_id=None,
    )


def turn_response_dict_to_task_result(task_id: str, payload: dict[str, Any]) -> TaskResult:
    """Map a ``run_turn`` / ``_run_turn_traced`` result dict to ``TaskResult`` (best-effort)."""
    content = str(payload.get("content") or "")
    low = content.lower()
    pending = payload.get("pending_action")
    status = "completed"
    failure_category: str | None = None

    if "local model request failed" in low or "chua nhan duoc phan hoi on dinh" in low:
        status = "failed"
        failure_category = "external_service"
    elif isinstance(pending, dict) and str(pending.get("action") or "").strip() == "desktop_tool_confirmation":
        status = "awaiting_confirmation"
    else:
        adv = payload.get("reasoning_advisory")
        if isinstance(adv, dict):
            err = adv.get("error")
            if isinstance(err, str) and err.strip():
                status = "blocked"

    detail = content if len(content) <= 12000 else content[:12000] + "…"

    return TaskResult(
        task_id=task_id,
        status=status,
        detail=detail,
        failure_category=failure_category,
        artifacts={"turn": {k: payload[k] for k in ("mode", "intent", "action", "control_mode") if k in payload}},
        evidence={
            "session_id": payload.get("session_id"),
            "model": payload.get("model"),
        },
        next_actions=[],
        module_name=RUNTIME_MODULE_NAME,
        capability=CHAT_TURN_CAPABILITY,
    )
