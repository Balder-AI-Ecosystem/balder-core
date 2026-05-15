from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AnswerGrounding:
    mode: str
    confidence: float
    contradiction_detected: bool
    primary_lane: str | None
    supporting_sources: list[str] = field(default_factory=list)
    supporting_paths: list[str] = field(default_factory=list)
    rationale: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GroundingJudge:
    def assess(
        self,
        hits: list[Any],
        *,
        primary_lane: str | None = None,
        self_query_claim: str | None = None,
        conflict_score: float = 0.0,
        graph_inference: bool = False,
    ) -> AnswerGrounding:
        claim = str(self_query_claim or "").strip()
        if claim in {"verified_from_code", "verified_from_runtime_state"}:
            return AnswerGrounding(
                mode="known_fact",
                confidence=0.98,
                contradiction_detected=False,
                primary_lane=primary_lane,
                rationale=f"Claim is backed directly by `{claim}` evidence.",
            )

        supporting_sources = [f"{getattr(hit, 'source', 'unknown')}:{getattr(hit, 'path', '')}" for hit in hits]
        supporting_paths = [str(getattr(hit, "path", "")) for hit in hits]
        contradiction = conflict_score >= 0.45 and len({getattr(hit, "source", "") for hit in hits}) > 1
        if contradiction:
            return AnswerGrounding(
                mode="insufficient_confidence",
                confidence=0.28,
                contradiction_detected=True,
                primary_lane=primary_lane,
                supporting_sources=supporting_sources,
                supporting_paths=supporting_paths,
                rationale="Local and external evidence disagree strongly enough that the answer should avoid hard claims.",
            )

        if hits:
            verified_hits = [
                hit
                for hit in hits
                if str(getattr(hit, "metadata", {}).get("verification_status") or "").lower()
                in {"verified", "triaged"}
            ]
            if verified_hits:
                top_score = max(float(getattr(hit, "score", 0.0) or 0.0) for hit in verified_hits)
                confidence = min(0.94, 0.58 + min(top_score / 8.0, 0.2) + (len(verified_hits) * 0.04))
                return AnswerGrounding(
                    mode="retrieved_grounded",
                    confidence=round(confidence, 3),
                    contradiction_detected=False,
                    primary_lane=primary_lane,
                    supporting_sources=supporting_sources,
                    supporting_paths=supporting_paths,
                    rationale="Answer is grounded in retrieved material with verified or triaged provenance.",
                )

        if graph_inference:
            return AnswerGrounding(
                mode="reasoned_inference",
                confidence=0.46,
                contradiction_detected=False,
                primary_lane=primary_lane,
                supporting_sources=supporting_sources,
                supporting_paths=supporting_paths,
                rationale="Answer depends on graph or topology inference rather than a directly verified fact artifact.",
            )

        return AnswerGrounding(
            mode="insufficient_confidence",
            confidence=0.18,
            contradiction_detected=False,
            primary_lane=primary_lane,
            supporting_sources=supporting_sources,
            supporting_paths=supporting_paths,
            rationale="There is not enough grounded evidence to support a confident answer.",
        )
