from __future__ import annotations

from dataclasses import dataclass, field

from .candidate_ranker import RankedCandidate


@dataclass
class ResolutionResult:
    chosen: RankedCandidate | None
    ambiguous: bool = False
    alternatives: list[RankedCandidate] = field(default_factory=list)


def resolve_element(ranked: list[RankedCandidate], *, score_epsilon: float = 0.25) -> ResolutionResult:
    if not ranked:
        return ResolutionResult(chosen=None)
    top = ranked[0]
    close = [r for r in ranked[1:3] if top.score - r.score <= score_epsilon]
    if close:
        return ResolutionResult(chosen=None, ambiguous=True, alternatives=[top, *close])
    return ResolutionResult(chosen=top, ambiguous=False, alternatives=[])
