from __future__ import annotations

from dataclasses import dataclass

from .locator_builder import LocatorCandidate


@dataclass
class RankedCandidate:
    candidate: LocatorCandidate
    score: float


def rank_candidates(
    candidates: list[LocatorCandidate],
    *,
    semantic_query: str = "",
    visible: bool = True,
    enabled: bool = True,
    container_match: bool = True,
    recency_boost: float = 0.0,
    prior_pattern_boost: float = 0.0,
) -> list[RankedCandidate]:
    q = (semantic_query or "").lower().strip()
    ranked: list[RankedCandidate] = []
    for c in candidates:
        score = 0.0
        if q and q in c.value.lower():
            score += 3.0
        if c.kind in {"accessible", "testid"}:
            score += 2.0
        if visible:
            score += 1.0
        if enabled:
            score += 0.5
        if container_match:
            score += 0.5
        score += recency_boost + prior_pattern_boost
        ranked.append(RankedCandidate(candidate=c, score=score))
    ranked.sort(key=lambda r: r.score, reverse=True)
    return ranked
