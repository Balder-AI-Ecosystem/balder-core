from __future__ import annotations

from typing import Any


def evaluate_belief_policy(
    *,
    belief_summary: dict[str, Any] | None,
    control_mode: str,
    pending_action: dict[str, Any] | None = None,
    action: str = "",
    action_surface: str = "",
) -> dict[str, Any]:
    belief = dict(belief_summary or {})
    decision = dict(belief.get("decision") or {})
    recommended_action = str(
        decision.get("recommended_action") or belief.get("recommended_action") or "continue"
    ).strip() or "continue"
    runtime_action_family = _runtime_action_family(
        control_mode=control_mode,
        pending_action=pending_action,
        action=action,
        action_surface=action_surface,
    )
    aligned = runtime_action_family == recommended_action
    task_type = str(belief.get("task_type") or "unknown").strip() or "unknown"
    return {
        "task_type": task_type,
        "belief_action": recommended_action,
        "runtime_action_family": runtime_action_family,
        "aligned": aligned,
        "mismatch_kind": None if aligned else f"belief_{recommended_action}_vs_runtime_{runtime_action_family}",
        "reason": _policy_reason(
            aligned=aligned,
            task_type=task_type,
            recommended_action=recommended_action,
            runtime_action_family=runtime_action_family,
        ),
        "confidence": float(decision.get("confidence") or belief.get("confidence") or 0.0),
    }


def summarize_belief_policy_analytics(summary: dict[str, Any] | None) -> dict[str, Any]:
    policy = dict(summary or {})
    aligned = bool(policy.get("aligned", False))
    confidence = float(policy.get("confidence") or 0.0)
    mismatch_kind = str(policy.get("mismatch_kind") or "").strip() or None
    return {
        "task_type": str(policy.get("task_type") or "unknown").strip() or "unknown",
        "belief_action": str(policy.get("belief_action") or "continue").strip() or "continue",
        "runtime_action_family": str(policy.get("runtime_action_family") or "continue").strip() or "continue",
        "alignment_state": "aligned" if aligned else "mismatch",
        "mismatch": 0 if aligned else 1,
        "mismatch_kind": mismatch_kind,
        "confidence": round(confidence, 2),
        "confidence_bucket": _confidence_bucket(confidence),
    }


def _runtime_action_family(
    *,
    control_mode: str,
    pending_action: dict[str, Any] | None,
    action: str,
    action_surface: str,
) -> str:
    if pending_action:
        return "ask_confirm"
    if str(control_mode or "").strip() == "critical":
        return "ask_confirm"
    if action == "lab_runtime_blocked":
        return "fail_closed"
    if str(action_surface or "").strip() == "web" and action in {"search_web_fresh_news", "read_navigation_destination"}:
        return "fetch_more"
    if str(control_mode or "").strip() == "experiment" or action == "execute_in_lab":
        return "continue"
    del action, action_surface
    return "continue"


def _policy_reason(
    *,
    aligned: bool,
    task_type: str,
    recommended_action: str,
    runtime_action_family: str,
) -> str:
    if aligned:
        return f"aligned:{task_type}:{recommended_action}"
    return f"mismatch:{task_type}:belief={recommended_action}:runtime={runtime_action_family}"


def _confidence_bucket(confidence: float) -> str:
    if confidence >= 0.85:
        return "high"
    if confidence >= 0.6:
        return "medium"
    return "low"