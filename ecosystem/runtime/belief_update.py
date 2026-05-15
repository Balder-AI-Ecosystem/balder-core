from __future__ import annotations

from typing import Any


def update_belief_state(
    *,
    task_type: str,
    primary_hypothesis: str,
    observations: list[dict[str, Any]],
    base_confidence: float,
    recommended_action: str,
) -> dict[str, Any]:
    hypotheses = _default_hypotheses(task_type=task_type, primary_hypothesis=primary_hypothesis)
    scores = {item["id"]: float(item["belief"]) for item in hypotheses}

    for observation in list(observations or []):
        _apply_observation(scores, task_type=task_type, observation=observation)

    normalized = _normalize_scores(scores)
    ranked = [
        {
            "id": item["id"],
            "label": item["label"],
            "belief": normalized.get(item["id"], 0.0),
        }
        for item in hypotheses
    ]
    ranked.sort(key=lambda item: item["belief"], reverse=True)
    top_belief = ranked[0]["belief"] if ranked else 0.0
    top_hypothesis = ranked[0] if ranked else None
    return {
        "hypotheses": ranked,
        "decision": {
            "recommended_action": _recommended_action_for_top_hypothesis(
                task_type=task_type,
                fallback=recommended_action,
                top_hypothesis=top_hypothesis,
                observations=observations,
            ),
            "confidence": round(max(float(base_confidence), top_belief), 2),
            "reason": _decision_reason(task_type=task_type, top_hypothesis=top_hypothesis),
        },
    }


def _default_hypotheses(*, task_type: str, primary_hypothesis: str) -> list[dict[str, Any]]:
    if task_type == "lab":
        return [
            {"id": "environment_ready", "label": "environment_ready", "belief": 0.5},
            {"id": "experiment_result_reliable", "label": "experiment_result_reliable", "belief": 0.3},
            {"id": "safe_to_continue", "label": "safe_to_continue", "belief": 0.2},
        ]
    if task_type == "web_research":
        return [
            {"id": "source_set_sufficient", "label": "source_set_sufficient", "belief": 0.5},
            {"id": "answer_grounded_enough", "label": "answer_grounded_enough", "belief": 0.3},
            {"id": "need_more_fetch", "label": "need_more_fetch", "belief": 0.2},
        ]
    if task_type == "office_side_effect":
        return [
            {"id": "payload_complete", "label": "payload_complete", "belief": 0.5},
            {"id": "confirmation_sufficient", "label": "confirmation_sufficient", "belief": 0.3},
            {"id": "execution_safe", "label": "execution_safe", "belief": 0.2},
        ]
    return [
        {"id": primary_hypothesis or "respond_directly", "label": primary_hypothesis or "respond_directly", "belief": 0.6},
        {"id": "need_more_context", "label": "need_more_context", "belief": 0.25},
        {"id": "confirmation_required", "label": "confirmation_required", "belief": 0.15},
    ]


def _apply_observation(scores: dict[str, float], *, task_type: str, observation: dict[str, Any]) -> None:
    source = str(observation.get("source") or "").strip()
    summary = str(observation.get("summary") or "").strip().lower()
    reliability = float(observation.get("reliability") or 0.0)
    boost = max(0.0, min(0.2, reliability * 0.2))

    if task_type == "web_research":
        if source == "route_surface":
            scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + boost
        if source == "web_search":
            if source == "web_search" and "article_count=0" in summary:
                scores["need_more_fetch"] = scores.get("need_more_fetch", 0.0) + max(boost, 0.35)
                scores["source_set_sufficient"] = max(
                    0.0,
                    scores.get("source_set_sufficient", 0.0) - max(0.15, boost),
                )
            if any(token in summary for token in ("extracted_article_count=1", "extracted_article_count=2", "extracted_article_count=3")):
                scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + max(boost, 0.18)
                scores["answer_grounded_enough"] = scores.get("answer_grounded_enough", 0.0) + max(boost, 0.14)
            if "source_count=2" in summary or "source_count=3" in summary or "source_count=4" in summary:
                scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + max(boost, 0.12)
            if "source_count=1" in summary:
                scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + max(boost, 0.06)
            if "article_content_chars=" in summary and not any(
                token in summary for token in ("article_content_chars=0", "article_content_chars=unknown")
            ):
                scores["answer_grounded_enough"] = scores.get("answer_grounded_enough", 0.0) + max(boost, 0.1)
                scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + max(boost, 0.08)
            if "has_crawl_signal=true" in summary:
                scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + max(boost, 0.08)
                scores["answer_grounded_enough"] = scores.get("answer_grounded_enough", 0.0) + max(boost, 0.06)
            if any(token in summary for token in ("search_status=failed", "crawler_status=failed", "article_status=failed")):
                scores["need_more_fetch"] = scores.get("need_more_fetch", 0.0) + max(boost, 0.22)
                scores["answer_grounded_enough"] = max(0.0, scores.get("answer_grounded_enough", 0.0) - max(0.08, boost))
        if source == "reasoning_advisory" and any(token in summary for token in ("need", "ground", "source")):
            scores["need_more_fetch"] = scores.get("need_more_fetch", 0.0) + max(boost, 0.4)
            scores["source_set_sufficient"] = max(
                0.0,
                scores.get("source_set_sufficient", 0.0) - max(0.2, boost),
            )
        if source == "grounding_contract":
            if any(token in summary for token in ("mode=grounded", "confidence_bucket=high")):
                scores["source_set_sufficient"] = scores.get("source_set_sufficient", 0.0) + max(boost, 0.14)
                scores["answer_grounded_enough"] = scores.get("answer_grounded_enough", 0.0) + max(boost, 0.18)
            if any(token in summary for token in ("mode=ungrounded", "mode=cautious", "confidence_bucket=low")):
                scores["need_more_fetch"] = scores.get("need_more_fetch", 0.0) + max(boost, 0.28)
                scores["answer_grounded_enough"] = max(0.0, scores.get("answer_grounded_enough", 0.0) - max(0.12, boost))
        return

    if task_type == "office_side_effect":
        if source == "intent_control":
            scores["payload_complete"] = scores.get("payload_complete", 0.0) + boost
        if source == "office_action":
            if "payload_ready=true" in summary:
                scores["payload_complete"] = scores.get("payload_complete", 0.0) + max(boost, 0.15)
            if any(token in summary for token in ("status=needs_confirmation", "pending=true")):
                scores["confirmation_sufficient"] = scores.get("confirmation_sufficient", 0.0) + max(boost, 0.12)
            if "status=completed" in summary:
                scores["execution_safe"] = scores.get("execution_safe", 0.0) + max(boost, 0.12)
        if source == "self_query":
            scores["confirmation_sufficient"] = scores.get("confirmation_sufficient", 0.0) + boost
        return

    if task_type == "lab":
        if source == "route_surface":
            scores["environment_ready"] = scores.get("environment_ready", 0.0) + boost
        if source == "intent_control":
            scores["safe_to_continue"] = scores.get("safe_to_continue", 0.0) + boost
        if source == "lab_execution":
            if any(token in summary for token in ("content_status=completed", "content_status=improved")):
                scores["safe_to_continue"] = scores.get("safe_to_continue", 0.0) + max(boost, 0.12)
            if any(token in summary for token in ("grounding_mode=grounded", "grounding_confidence_bucket=high")):
                scores["experiment_result_reliable"] = scores.get("experiment_result_reliable", 0.0) + max(boost, 0.18)
            if any(token in summary for token in ("grounding_mode=ungrounded", "grounding_mode=cautious", "grounding_confidence_bucket=low")):
                scores["experiment_result_reliable"] = max(
                    0.0,
                    scores.get("experiment_result_reliable", 0.0) - max(0.14, boost),
                )
                scores["safe_to_continue"] = max(0.0, scores.get("safe_to_continue", 0.0) - max(0.1, boost))
        if source == "grounding_contract" and any(token in summary for token in ("mode=grounded", "confidence_bucket=high")):
            scores["experiment_result_reliable"] = scores.get("experiment_result_reliable", 0.0) + max(boost, 0.12)
        return

    if source == "intent_control":
        first_key = next(iter(scores.keys()), None)
        if first_key is not None:
            scores[first_key] = scores.get(first_key, 0.0) + boost
    if source == "self_query":
        scores["need_more_context"] = scores.get("need_more_context", 0.0) + boost


def _normalize_scores(scores: dict[str, float]) -> dict[str, float]:
    positive = {key: max(0.0, float(value)) for key, value in scores.items()}
    total = sum(positive.values())
    if total <= 0:
        count = max(1, len(positive))
        return {key: round(1.0 / count, 2) for key in positive}
    return {key: round(value / total, 2) for key, value in positive.items()}


def _decision_reason(*, task_type: str, top_hypothesis: dict[str, Any] | None) -> str:
    if top_hypothesis is None:
        return "no_hypothesis"
    return f"{task_type}:{top_hypothesis['label']}"


def _recommended_action_for_top_hypothesis(
    *,
    task_type: str,
    fallback: str,
    top_hypothesis: dict[str, Any] | None,
    observations: list[dict[str, Any]],
) -> str:
    if task_type == "lab" and _has_blocked_lab_observation(observations):
        return "fail_closed"
    if task_type == "web_research" and _has_weak_grounding_observation(observations) and not _has_strong_web_evidence(observations):
        return "fetch_more"
    if top_hypothesis is None:
        return fallback
    label = str(top_hypothesis.get("label") or "").strip()
    if task_type == "web_research" and label == "need_more_fetch":
        return "fetch_more"
    return fallback


def _has_blocked_lab_observation(observations: list[dict[str, Any]]) -> bool:
    for observation in list(observations or []):
        summary = str(observation.get("summary") or "").strip().lower()
        if "lab_runtime_blocked" in summary:
            return True
        if "lab" in summary and any(token in summary for token in ("blocked", "not_ready", "not ready")):
            return True
    return False


def _has_weak_grounding_observation(observations: list[dict[str, Any]]) -> bool:
    for observation in list(observations or []):
        source = str(observation.get("source") or "").strip()
        summary = str(observation.get("summary") or "").strip().lower()
        if source != "grounding_contract":
            continue
        if any(token in summary for token in ("mode=ungrounded", "mode=cautious", "confidence_bucket=low")):
            return True
    return False


def _has_strong_web_evidence(observations: list[dict[str, Any]]) -> bool:
    for observation in list(observations or []):
        source = str(observation.get("source") or "").strip()
        summary = str(observation.get("summary") or "").strip().lower()
        if source != "web_search":
            continue
        if "article_count=0" in summary:
            continue
        if any(token in summary for token in ("has_crawl_signal=true", "article_content_chars=")) and not any(
            token in summary for token in ("article_content_chars=0", "article_content_chars=unknown")
        ):
            return True
        if any(token in summary for token in ("source_count=1", "source_count=2", "source_count=3", "source_count=4")):
            return True
    return False