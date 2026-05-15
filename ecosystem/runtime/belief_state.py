from __future__ import annotations

from typing import Any

from ecosystem.runtime.belief_reliability import belief_reliability
from ecosystem.runtime.belief_update import update_belief_state


def build_belief_summary(
    *,
    message: str,
    intent,
    control: dict[str, Any],
    surface_decision,
    reasoning_advisory: dict[str, Any],
    self_query,
    extra_observations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    surface = str(getattr(surface_decision, "action_surface", "") or "general").strip() or "general"
    control_mode = str(control.get("control_mode") or "chat").strip() or "chat"
    task_type = _task_type_for_surface(surface=surface, control_mode=control_mode)
    message_text = str(message or "").strip()
    primary_hypothesis = _primary_hypothesis_label(
        task_type=task_type,
        control_mode=control_mode,
        intent_name=str(getattr(intent, "intent", "") or ""),
    )
    reasoning_used = bool(reasoning_advisory.get("used"))
    self_query_active = bool(getattr(self_query, "activated", False))
    observations = [
        {
            "source": "route_surface",
            "kind": "surface_selection",
            "reliability": belief_reliability("route_surface"),
            "summary": f"surface={surface}",
        },
        {
            "source": "intent_control",
            "kind": "control_decision",
            "reliability": belief_reliability("intent_control"),
            "summary": (
                f"intent={str(getattr(intent, 'intent', '') or 'unknown')} "
                f"mode={str(getattr(intent, 'mode', '') or 'chat')} control={control_mode}"
            ),
        },
    ]
    if reasoning_used:
        observations.append(
            {
                "source": "reasoning_advisory",
                "kind": "advisory_result",
                "reliability": belief_reliability("reasoning_advisory"),
                "summary": str(((reasoning_advisory.get("advisory") or {}).get("summary") or "advisory_used")).strip()
                or "advisory_used",
            }
        )
    if self_query_active:
        observations.append(
            {
                "source": "self_query",
                "kind": "self_model_lookup",
                "reliability": belief_reliability("self_query"),
                "summary": str(getattr(self_query, "query_type", "") or "self_query").strip() or "self_query",
            }
        )
    observations.extend(dict(item) for item in list(extra_observations or []) if isinstance(item, dict))
    confidence = 0.78 if surface != "general" else 0.62
    if reasoning_used:
        confidence = min(0.9, confidence + 0.05)
    if self_query_active:
        confidence = min(0.92, confidence + 0.03)
    update_result = update_belief_state(
        task_type=task_type,
        primary_hypothesis=primary_hypothesis,
        observations=observations,
        base_confidence=confidence,
        recommended_action=_recommended_action(
            control_mode=control_mode,
            task_type=task_type,
            intent_name=str(getattr(intent, "intent", "") or ""),
        ),
    )
    return {
        "task_type": task_type,
        "primary_hypothesis": primary_hypothesis,
        "confidence": round(confidence, 2),
        "recommended_action": update_result["decision"]["recommended_action"],
        "observations": observations,
        "hypotheses": update_result["hypotheses"],
        "decision": update_result["decision"],
        "message_excerpt": message_text[:160],
    }


def extend_belief_summary(
    belief_summary: dict[str, Any] | None,
    *,
    extra_observations: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    summary = dict(belief_summary or {})
    observations = [dict(item) for item in list(summary.get("observations") or []) if isinstance(item, dict)]
    observations.extend(dict(item) for item in list(extra_observations or []) if isinstance(item, dict))
    if not summary or not extra_observations:
        return summary or belief_summary
    update_result = update_belief_state(
        task_type=str(summary.get("task_type") or "general_reasoning").strip() or "general_reasoning",
        primary_hypothesis=str(summary.get("primary_hypothesis") or "respond_directly").strip() or "respond_directly",
        observations=observations,
        base_confidence=float(summary.get("confidence") or 0.0),
        recommended_action=str(summary.get("recommended_action") or "continue").strip() or "continue",
    )
    summary["observations"] = observations
    summary["recommended_action"] = update_result["decision"]["recommended_action"]
    summary["hypotheses"] = update_result["hypotheses"]
    summary["decision"] = update_result["decision"]
    return summary


def _task_type_for_surface(*, surface: str, control_mode: str) -> str:
    if control_mode == "experiment" or surface == "lab":
        return "lab"
    if surface == "web":
        return "web_research"
    if surface == "office":
        return "office_side_effect"
    if surface == "desktop":
        return "desktop_action"
    return "general_reasoning"


def _primary_hypothesis_label(*, task_type: str, control_mode: str, intent_name: str) -> str:
    if task_type == "lab":
        return "environment_ready"
    if task_type == "web_research":
        return "source_set_sufficient"
    if task_type == "office_side_effect":
        return "payload_complete"
    if control_mode == "critical":
        return "confirmation_required"
    if intent_name:
        return intent_name
    return "respond_directly"


def _recommended_action(*, control_mode: str, task_type: str, intent_name: str) -> str:
    if task_type == "lab" and intent_name == "lab_runtime_blocked":
        return "fail_closed"
    if control_mode == "critical":
        return "ask_confirm"
    if control_mode == "experiment":
        return "continue"
    return "continue"