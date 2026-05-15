"""Regression eval core (registry, runner) + aggregate re-exports."""

# registry + runner first: self_upgrade.autonomy imports these while this package is loading.
from ..benchmarks.capability_matrix import (
    CapabilityMatrixRunner,
    CapabilityMatrixResult,
    CapabilitySuite,
    CapabilitySuiteResult,
)
from ..benchmarks.soak_campaign import SoakCampaignResult, SoakCampaignRound, SoakCampaignRunner
from ..benchmarks.soak_proveout import SoakProveOutResult, SoakProveOutRunner
from ..benchmarks.soak_runner import SoakProbeResult, SoakRunResult, SoakRunner
from ..benchmarks.software_interaction_benchmark import (
    SoftwareInteractionBenchmarkResult,
    SoftwareInteractionBenchmarkRunner,
)
from ..benchmarks.transcript_grader import TranscriptGradeItem, TranscriptGradeResult, TranscriptGradeRunner
from ..readiness.autonomy_outcome import (
    AutonomyOutcomeGradeResult,
    AutonomyOutcomeGradeRunner,
    AutonomyOutcomeItem,
)
from ..readiness.desktop_control_flow import (
    DesktopControlCaseResult,
    DesktopControlFlowResult,
    DesktopControlFlowRunner,
)
from ..readiness.office_flow_regression import (
    OfficeFlowCaseResult,
    OfficeFlowRegressionResult,
    OfficeFlowRegressionRunner,
)
from ..readiness.product_readiness import ProductReadinessGate, ProductReadinessResult, ProductReadinessRunner
from .registry import EvalCase, EvalRegistry
from .runner import EvalRun, EvalRunner

__all__ = [
    "AutonomyOutcomeGradeResult",
    "AutonomyOutcomeGradeRunner",
    "AutonomyOutcomeItem",
    "CapabilityMatrixRunner",
    "CapabilityMatrixResult",
    "CapabilitySuite",
    "CapabilitySuiteResult",
    "DesktopControlCaseResult",
    "DesktopControlFlowResult",
    "DesktopControlFlowRunner",
    "EvalCase",
    "EvalRegistry",
    "EvalRun",
    "EvalRunner",
    "OfficeFlowCaseResult",
    "OfficeFlowRegressionResult",
    "OfficeFlowRegressionRunner",
    "ProductReadinessGate",
    "ProductReadinessResult",
    "ProductReadinessRunner",
    "SoftwareInteractionBenchmarkResult",
    "SoftwareInteractionBenchmarkRunner",
    "SoakCampaignResult",
    "SoakCampaignRound",
    "SoakCampaignRunner",
    "SoakProveOutResult",
    "SoakProveOutRunner",
    "SoakProbeResult",
    "SoakRunResult",
    "SoakRunner",
    "TranscriptGradeItem",
    "TranscriptGradeResult",
    "TranscriptGradeRunner",
]
