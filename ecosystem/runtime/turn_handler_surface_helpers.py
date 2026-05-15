from __future__ import annotations

from typing import Any

from ecosystem.domains.action_router import record_routing_outcome
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.kernel.intent import IntentDecision
from ecosystem.observability.events import emit_event
from ecosystem.runtime.belief_calibration import record_belief_calibration_event
from ecosystem.runtime.belief_reliability import belief_reliability
from ecosystem.runtime.belief_policy import evaluate_belief_policy, summarize_belief_policy_analytics
from ecosystem.runtime.belief_state import build_belief_summary, extend_belief_summary


def default_reasoning_escalation() -> dict[str, Any]:
    return {
        "should_escalate": False,
        "reason": "not_needed",
        "priority": "low",
        "target_role": "planner_reasoner",
        "advisory_only": True,
    }


def default_reasoning_advisory() -> dict[str, Any]:
    return {
        "used": False,
        "latency_ms": 0,
        "error": None,
        "advisory": None,
        "model": None,
    }


def build_observe_page_request(goal: str) -> ToolActionRequest:
    return ToolActionRequest(
        adapter_name="browser_session",
        action="observe_page",
        target="",
        parameters={"goal": str(goal or "").strip()},
        policy_approved=True,
        timeout_seconds=25,
    )


def build_capture_screen_request() -> ToolActionRequest:
    return ToolActionRequest(
        adapter_name="gui",
        action="capture_screen",
        parameters={"max_width": 1920, "max_height": 1080},
        policy_approved=True,
        timeout_seconds=25,
    )


def build_ocr_image_request(image_path: str) -> ToolActionRequest:
    return ToolActionRequest(
        adapter_name="gui",
        action="ocr_image",
        target=str(image_path or "").strip(),
        policy_approved=True,
        timeout_seconds=25,
    )


def desktop_pending_action(desktop_plan, desktop_tool_result: dict[str, Any] | None) -> dict[str, Any] | None:
    if not getattr(desktop_plan, "matched", False):
        return None
    payload = dict(desktop_tool_result or {})
    evidence = dict((payload.get("output") or {}).get("evidence") or {})
    evidence_pending = dict(evidence.get("pending_action") or {})
    if (
        str(payload.get("status") or "").strip() == "completed"
        and str(evidence_pending.get("kind") or "").strip() == "registration_submit_confirmation"
    ):
        return {
            "control_mode": "desktop",
            "action": "desktop_tool_confirmation",
            "status": "pending",
            "summary": f"Submit registration form via `{evidence_pending.get('target') or 'submit button'}`",
            "intent": "registration_submit_confirmation",
            "subject": "registration_submit",
            "adapter_name": str(evidence_pending.get("adapter_name") or "browser_session").strip(),
            "tool_action": str(evidence_pending.get("action") or "click_text").strip(),
            "target": evidence_pending.get("target"),
            "parameters": dict(evidence_pending.get("parameters") or {}),
            "canonical_target": str(evidence_pending.get("target") or "").strip(),
            "confirmation_token": str(evidence_pending.get("confirmation_token") or "").strip(),
            "preview": dict(evidence_pending),
        }
    if str(payload.get("status") or "").strip() != "awaiting_confirmation":
        return None
    confirmation_token = str(payload.get("confirmation_token") or "").strip()
    if not confirmation_token:
        return None
    preview = dict(payload.get("preview") or {})
    parameters = dict(getattr(desktop_plan, "parameters", {}) or {})
    expected_process_id = int(preview.get("expected_process_id") or 0)
    expected_window_handle = str(preview.get("expected_window_handle") or "").strip()
    preview_window_title = str(preview.get("window_title") or "").strip()
    if expected_process_id and not int(parameters.get("expected_process_id") or 0):
        parameters["expected_process_id"] = expected_process_id
    if expected_window_handle and not str(parameters.get("expected_window_handle") or "").strip():
        parameters["expected_window_handle"] = expected_window_handle
    if preview_window_title and not str(parameters.get("window_title") or "").strip():
        parameters["window_title"] = preview_window_title
    return {
        "control_mode": "desktop",
        "action": "desktop_tool_confirmation",
        "status": "pending",
        "summary": str(getattr(desktop_plan, "summary", "") or "").strip(),
        "intent": str(getattr(desktop_plan, "intent", "") or "").strip(),
        "subject": str(getattr(desktop_plan, "subject", "") or "").strip(),
        "adapter_name": str(getattr(desktop_plan, "adapter_name", "") or "").strip(),
        "tool_action": str(getattr(desktop_plan, "action", "") or "").strip(),
        "target": getattr(desktop_plan, "target", None),
        "parameters": parameters,
        "canonical_target": str(getattr(desktop_plan, "canonical_target", "") or "").strip(),
        "confirmation_token": confirmation_token,
        "preview": preview,
    }


def finalize_short_circuit_turn(
    *,
    history,
    kb,
    memory_module,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    intent: IntentDecision,
    content: str,
    model: str,
    action: str,
    primary_lane: str,
    detail_key: str,
    detail_value: dict[str, Any],
    result_sections: dict[str, Any],
    surface_metadata: dict[str, Any] | None = None,
    execution_failure_reason: str | None = None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event_fn = event_emitter
    reasoning_escalation = default_reasoning_escalation()
    reasoning_advisory = default_reasoning_advisory()
    grounding_contract = memory_module.assess_grounding(kb, [], primary_lane=primary_lane)
    surface_payload = dict(surface_metadata or {})
    control_mode = _short_circuit_control_mode(surface_payload=surface_payload, detail_value=detail_value)
    belief_summary = build_belief_summary(
        message=message,
        intent=intent,
        control={"control_mode": control_mode},
        surface_decision=_ShortCircuitSurfaceDecision(surface_payload),
        reasoning_advisory=reasoning_advisory,
        self_query=_NoSelfQuery(),
        extra_observations=_short_circuit_extra_observations(
            action_surface=str(surface_payload.get("action_surface") or ""),
            detail_value=detail_value,
        ),
    )
    belief_summary = extend_belief_summary(
        belief_summary,
        extra_observations=_grounding_contract_observations(grounding_contract),
    )
    assistant_meta = {
        "mode": intent.mode,
        "intent": intent.intent,
        "control_mode": "chat",
        "action": action,
        "reasoning_would_escalate": False,
        "reasoning_escalation_reason": "not_needed",
        "reasoning_target_role": "planner_reasoner",
        "reasoning_advisory_used": False,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "belief_summary": belief_summary,
        detail_key: detail_value,
        **surface_payload,
    }
    runtime_control_mode = _guarded_short_circuit_control_mode(
        action=action,
        belief_summary=belief_summary,
        fallback="chat",
    )
    belief_policy_summary = evaluate_belief_policy(
        belief_summary=belief_summary,
        control_mode=runtime_control_mode,
        pending_action=None,
        action=action,
        action_surface=str(surface_payload.get("action_surface") or ""),
    )
    belief_policy_analytics = summarize_belief_policy_analytics(belief_policy_summary)
    assistant_meta["belief_policy_summary"] = belief_policy_summary
    assistant_meta["belief_policy_analytics"] = belief_policy_analytics
    assistant_meta["control_mode"] = runtime_control_mode
    memory_module.save_history_message(history, "assistant", content, meta=assistant_meta)
    record_belief_calibration_event(
        belief_summary=belief_summary,
        belief_policy_summary=belief_policy_summary,
        belief_policy_analytics=belief_policy_analytics,
        session_id=session_id,
        action=action,
        control_mode=runtime_control_mode,
    )
    result = {
        "content": content,
        "model": model,
        "mode": intent.mode,
        "control_mode": runtime_control_mode,
        "action": action,
        "intent": intent.intent,
        "complexity": intent.complexity,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "pending_action": None,
        "desktop_action": None,
        "self_query_type": None,
        "reasoning_escalation": reasoning_escalation,
        "reasoning_advisory": reasoning_advisory,
        "belief_summary": belief_summary,
        "belief_policy_summary": belief_policy_summary,
        "belief_policy_analytics": belief_policy_analytics,
        "grounding": grounding_contract,
        "knowledge_hits": [],
        **surface_payload,
    }
    result.update(result_sections)
    emit_event_fn(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "control_mode": runtime_control_mode,
            "action": action,
            "intent": intent.intent,
            "model": model,
            "session_id": session_id or "default",
            "turn_note_last_mode": turn_note.get("last_mode"),
            "turn_note_open_loop": turn_note.get("open_loop"),
            "knowledge_hits": 0,
            "self_query_type": None,
            "reasoning_would_escalate": False,
            "reasoning_escalation_reason": "not_needed",
            "reasoning_target_role": "planner_reasoner",
            "reasoning_latency_ms": 0,
            "reasoning_advisory_used": False,
            "reasoning_model": None,
            "reasoning_error": None,
            "belief_summary": belief_summary,
            "belief_policy_summary": belief_policy_summary,
            "belief_policy_analytics": belief_policy_analytics,
            "intent_confidence_score": intent.confidence,
            "knowledge_conflict_score": memory_module.knowledge_conflict_score(kb),
            "answer_confidence_mode": grounding_contract.get("mode"),
            "answer_confidence_score": grounding_contract.get("confidence"),
            "execution_failure_reason": execution_failure_reason,
            **surface_payload,
        },
    )
    emit_event_fn(
        "belief_policy_evaluated",
        {
            "message": message,
            "session_id": session_id or "default",
            "intent": intent.intent,
            "control_mode": runtime_control_mode,
            "action": action,
            "belief_policy_summary": belief_policy_summary,
            "belief_policy_analytics": belief_policy_analytics,
            **surface_payload,
        },
    )
    record_routing_outcome(
        message=message,
        entry_module=surface_payload.get("entry_module"),
        action_surface=surface_payload.get("action_surface"),
        session_id=session_id,
    )
    return result


class _NoSelfQuery:
    activated = False
    query_type = ""


class _ShortCircuitSurfaceDecision:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.action_surface = str(payload.get("action_surface") or "general")


def _short_circuit_extra_observations(*, action_surface: str, detail_value: dict[str, Any]) -> list[dict[str, Any]]:
    detail = dict(detail_value or {})
    if not detail:
        return []
    if action_surface == "web":
        article_count = detail.get("article_count")
        return [
            {
                "source": "web_search",
                "kind": "search_status",
                "reliability": belief_reliability("web_search"),
                "summary": (
                    f"web_search search_status={str(detail.get('search_status') or 'unknown').strip()} "
                    f"crawler_status={str(detail.get('crawler_status') or 'unknown').strip()} "
                    f"article_status={str(detail.get('article_status') or 'unknown').strip()} "
                    f"article_count={str(article_count).strip() if article_count is not None else 'unknown'} "
                    f"headline_count={str(detail.get('headline_count')).strip() if detail.get('headline_count') is not None else 'unknown'} "
                    f"source_count={str(detail.get('source_count')).strip() if detail.get('source_count') is not None else 'unknown'} "
                    f"extracted_article_count={str(detail.get('extracted_article_count')).strip() if detail.get('extracted_article_count') is not None else 'unknown'} "
                    f"article_content_chars={str(detail.get('article_content_chars')).strip() if detail.get('article_content_chars') is not None else 'unknown'} "
                    f"has_crawl_signal={str(bool(detail.get('has_crawl_signal', False))).lower()} "
                    f"primary_url={str(detail.get('primary_url') or '').strip() or 'unknown'}"
                ).strip(),
            }
        ]
    if action_surface != "lab":
        return []
    return [
        {
            "source": "lab_runtime",
            "kind": "runtime_status",
            "reliability": belief_reliability("lab_runtime"),
            "summary": (
                f"lab_runtime status={str(detail.get('status') or 'unknown').strip()} "
                f"writable_lab_ready={bool(detail.get('writable_lab_ready', False))} "
                f"effective_mode={str(detail.get('effective_mode') or 'unknown').strip()} "
                f"reason={str(detail.get('reason') or 'unknown').strip()}"
            ).strip(),
        }
    ]


def _short_circuit_control_mode(*, surface_payload: dict[str, Any], detail_value: dict[str, Any]) -> str:
    if str(surface_payload.get("action_surface") or "").strip() == "office":
        status = str((detail_value or {}).get("status") or "").strip()
        if status in {"needs_confirmation", "pending"}:
            return "critical"
    return "chat"


def _guarded_short_circuit_control_mode(*, action: str, belief_summary: dict[str, Any], fallback: str) -> str:
    if str(action or "").strip() == "lab_runtime_blocked":
        return "fail_closed"
    task_type = str((belief_summary or {}).get("task_type") or "").strip()
    decision = dict((belief_summary or {}).get("decision") or {})
    recommended_action = str(decision.get("recommended_action") or "").strip()
    if recommended_action == "fail_closed":
        return "fail_closed"
    if task_type == "web_research" and recommended_action == "fetch_more":
        return "fetch_more"
    return str(fallback or "chat").strip() or "chat"


def _grounding_contract_observations(grounding_contract: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = dict(grounding_contract or {})
    if not payload:
        return []
    confidence = float(payload.get("confidence") or 0.0)
    if confidence >= 0.8:
        confidence_bucket = "high"
    elif confidence >= 0.6:
        confidence_bucket = "medium"
    else:
        confidence_bucket = "low"
    return [
        {
            "source": "grounding_contract",
            "kind": "answer_grounding",
            "reliability": belief_reliability("grounding_contract"),
            "summary": (
                f"mode={str(payload.get('mode') or 'unknown').strip()} "
                f"confidence={round(confidence, 2)} "
                f"confidence_bucket={confidence_bucket} "
                f"primary_lane={str(payload.get('primary_lane') or 'unknown').strip()}"
            ).strip(),
        }
    ]