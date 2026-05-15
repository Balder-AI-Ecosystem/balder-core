"""Normalized turn result envelope (JAVIS_ROUTING_ARCHITECTURE §7.12, §8.5)."""

from __future__ import annotations

from typing import Any


def build_turn_result_contract(
    *,
    content: str,
    model: str,
    intent_mode: str,
    intent_label: str,
    control_mode: str,
    control_action: str,
    routing_snapshot: Any | None,
    knowledge_hits_count: int,
) -> dict[str, Any]:
    status = "ok"
    retryable = False
    next_action: str | None = None

    if routing_snapshot is not None:
        ws = str(getattr(routing_snapshot, "web_navigation_status", "") or "")
        if ws == "missed":
            status = "degraded"
            retryable = True
            next_action = "clarify_or_rephrase_web_request"
        oc = str(getattr(routing_snapshot, "routing_outcome_code", "") or "")
        if oc in {"weak_match", "conflict_match", "matched_but_unexecutable"}:
            status = "degraded" if status == "ok" else status

    return {
        "status": status,
        "message_preview": str(content or "")[:2000],
        "model": model,
        "intent_mode": intent_mode,
        "intent_label": intent_label,
        "control_mode": control_mode,
        "control_action": control_action,
        "artifacts": {
            "knowledge_hits_count": knowledge_hits_count,
        },
        "next_action": next_action,
        "retryable": retryable,
    }
