from __future__ import annotations

from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import update_trace_metadata


def publish_reasoning_coordination(
    *,
    flow_id: str,
    message: str,
    session_id: str | None,
    turn_note: dict,
    intent,
    control: dict,
    self_query,
    reasoning_escalation: dict,
    reasoning_advisory: dict,
    belief_summary: dict | None = None,
    trace_updater=update_trace_metadata,
    event_emitter=emit_event,
) -> None:
    trace_updater(
        flow_id=flow_id,
        metadata={
            "mode": intent.mode,
            "control_mode": control["control_mode"],
            "action": control["action"],
            "intent": intent.intent,
            "message": message[:240],
            "session_id": session_id or "default",
            "turn_note_last_mode": turn_note.get("last_mode"),
            "turn_note_open_loop": turn_note.get("open_loop"),
            "self_query_type": self_query.query_type if self_query.activated else None,
            "self_query_claim": self_query.claim_label if self_query.activated else None,
            "reasoning_would_escalate": reasoning_escalation["should_escalate"],
            "reasoning_escalation_reason": reasoning_escalation["reason"],
            "reasoning_target_role": reasoning_escalation["target_role"],
            "reasoning_advisory_only": reasoning_escalation["advisory_only"],
            "reasoning_latency_ms": reasoning_advisory["latency_ms"],
            "reasoning_advisory_used": reasoning_advisory["used"],
            "belief_task_type": (belief_summary or {}).get("task_type"),
            "belief_primary_hypothesis": (belief_summary or {}).get("primary_hypothesis"),
            "belief_confidence": (belief_summary or {}).get("confidence"),
        },
    )
    event_emitter(
        "reasoning_escalation_scored",
        {
            "reasoning_would_escalate": reasoning_escalation["should_escalate"],
            "reasoning_escalation_reason": reasoning_escalation["reason"],
            "reasoning_target_role": reasoning_escalation["target_role"],
            "reasoning_priority": reasoning_escalation["priority"],
            "reasoning_advisory_only": reasoning_escalation["advisory_only"],
            "reasoning_latency_ms": reasoning_advisory["latency_ms"],
            "reasoning_advisory_used": reasoning_advisory["used"],
            "reasoning_model": reasoning_advisory.get("model"),
            "reasoning_error": reasoning_advisory.get("error"),
            "belief_summary": belief_summary or {},
        },
    )
