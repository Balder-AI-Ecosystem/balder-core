"""Benchmark adapters for LAB and offline eval."""

from .capability_matrix import CapabilityMatrixRunner, CapabilitySuite
from .context_capsule_benchmark import _score_result
from .format_stability_benchmark import (
    _parse_auto_repair_json,
    _parse_enum_only,
    _parse_key_value,
    _parse_safe_parser,
    _parse_simple_json,
    _parse_strict_json,
    _parse_tag_based,
)
from .router_model_benchmark import _leaderboard, _normalize, _parse_tagged_router_output
from .soak_runner import SoakRunner
from .software_interaction_benchmark import SoftwareInteractionBenchmarkRunner
from .transcript_grader import TranscriptGradeRunner

__all__ = [
    "CapabilityMatrixRunner",
    "CapabilitySuite",
    "SoakRunner",
    "SoftwareInteractionBenchmarkRunner",
    "TranscriptGradeRunner",
    "_leaderboard",
    "_normalize",
    "_parse_auto_repair_json",
    "_parse_enum_only",
    "_parse_key_value",
    "_parse_safe_parser",
    "_parse_simple_json",
    "_parse_strict_json",
    "_parse_tag_based",
    "_parse_tagged_router_output",
    "_score_result",
    "run_jarvis_specific_benchmark",
]


def __getattr__(name: str):
    if name == "run_jarvis_specific_benchmark":
        from .jarvis_specific_benchmark import run_jarvis_specific_benchmark

        return run_jarvis_specific_benchmark
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
