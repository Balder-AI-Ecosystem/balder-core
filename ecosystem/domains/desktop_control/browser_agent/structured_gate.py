from __future__ import annotations

from typing import Any

from .resolvers.candidate_ranker import rank_candidates
from .resolvers.element_resolver import resolve_element
from .resolvers.locator_builder import build_locator_candidates


def should_run_structured_locator_gate(semantic_target: dict[str, Any] | None) -> bool:
    if not semantic_target:
        return False
    role = str(semantic_target.get("role") or semantic_target.get("target_role") or "").strip()
    name = str(semantic_target.get("name") or "").strip()
    testid = str(semantic_target.get("testid") or semantic_target.get("data_testid") or "").strip()
    element_id = str(semantic_target.get("id") or "").strip()
    if testid and (role or element_id):
        return True
    if element_id and role:
        return True
    return bool(role and name)


def analyze_structured_locator_ranking(
    *,
    label: str,
    semantic_target: dict[str, Any],
    score_epsilon: float = 0.28,
) -> dict[str, Any]:
    """
    Returns:
      {"status": "skip"} — không đủ hint cấu trúc hoặc không có đủ ứng viên để so khớp.
      {"status": "ok", "top": str, "score": float} — một ứng viên rõ ràng (hoặc không tie).
      {"status": "ambiguous", "alternatives": list[str]} — nhiều ứng viên cùng điểm (resolver).
    """

    if not should_run_structured_locator_gate(semantic_target):
        return {"status": "skip"}
    role = str(semantic_target.get("role") or semantic_target.get("target_role") or "").strip()
    name = str(semantic_target.get("name") or "").strip()
    testid = str(semantic_target.get("testid") or semantic_target.get("data_testid") or "").strip()
    element_id = str(semantic_target.get("id") or "").strip()
    use_name = (name or label) if role else name
    text_token = ""
    if not testid and not element_id:
        text_token = label
    elif role and not (testid or element_id):
        text_token = label
    candidates = build_locator_candidates(
        role=role,
        name=use_name,
        testid=testid,
        element_id=element_id,
        text=text_token,
    )
    if len(candidates) < 2:
        return {"status": "skip"}
    ranked = rank_candidates(candidates, semantic_query=label)
    resolution = resolve_element(ranked, score_epsilon=score_epsilon)
    if resolution.ambiguous:
        alts: list[str] = []
        for r in resolution.alternatives:
            alts.append(f"{r.candidate.kind}:{r.candidate.value}")
        return {"status": "ambiguous", "alternatives": alts[:8]}
    if resolution.chosen:
        chosen = resolution.chosen.candidate
        selector = str(chosen.meta.get("selector") or "").strip()
        if not selector:
            for ranked_candidate in ranked:
                selector = str(ranked_candidate.candidate.meta.get("selector") or "").strip()
                if selector:
                    break
        return {
            "status": "ok",
            "top": f"{chosen.kind}:{chosen.value}",
            "score": resolution.chosen.score,
            "kind": chosen.kind,
            "value": chosen.value,
            "selector": selector,
        }
    return {"status": "skip"}
