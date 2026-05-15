from __future__ import annotations

from dataclasses import dataclass


@dataclass
class VisualReadingResult:
    summary: str
    confidence: float
    source: str = "vision_stub"


def visual_read_stub(*, reason: str = "vision_lane_disabled") -> VisualReadingResult:
    """Placeholder: real vision stays in vision_inspector.py; browser DOM path is preferred."""

    return VisualReadingResult(summary="", confidence=0.0, source=reason)
