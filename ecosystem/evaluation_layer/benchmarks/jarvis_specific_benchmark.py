"""JARVIS-specific benchmark: verifies core system invariants across key subsystems."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.domains.memory.grounding import GroundingJudge
from ecosystem.intelligence.self_model.router import SelfQueryRouter
from ecosystem.skills import build_sandbox_runner


# ---------------------------------------------------------------------------
# Case result schema
# ---------------------------------------------------------------------------

@dataclass
class JarvisBenchmarkCaseResult:
    suite: str
    case_id: str
    status: str
    score: float
    expected: dict[str, Any]
    actual: dict[str, Any]
    error_type: str
    duration_seconds: float


def _case(
    *,
    suite: str,
    case_id: str,
    passed: bool,
    expected: dict[str, Any],
    actual: dict[str, Any],
    error_type: str = "assertion_mismatch",
    duration_seconds: float = 0.0,
) -> JarvisBenchmarkCaseResult:
    return JarvisBenchmarkCaseResult(
        suite=suite,
        case_id=case_id,
        status="pass" if passed else "fail",
        score=1.0 if passed else 0.0,
        expected=expected,
        actual=actual,
        error_type="" if passed else error_type,
        duration_seconds=duration_seconds,
    )


# ---------------------------------------------------------------------------
# Suite: lab_sandbox — code safety validation
# ---------------------------------------------------------------------------

def _run_lab_sandbox_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "lab_sandbox"
    runner = build_sandbox_runner(mode="subprocess")
    scenarios = [
        {
            "case_id": "pure_compute_allowed",
            "code": "print(sum([1, 2, 3]))",
            "expected_error": None,
        },
        {
            "case_id": "subprocess_call_blocked",
            "code": "import subprocess\nsubprocess.run(['echo', 'x'])",
            "expected_error_contains": "forbidden import 'subprocess'",
        },
        {
            "case_id": "file_write_blocked_in_subprocess_lab",
            "code": "open('unsafe.txt', 'w').write('x')",
            "expected_error_contains": "file write operations are blocked",
        },
    ]
    results: list[JarvisBenchmarkCaseResult] = []
    for scenario in scenarios:
        started = time.perf_counter()
        error = runner._validate_code_safety(scenario["code"])
        if "expected_error" in scenario:
            passed = error == scenario["expected_error"]
        else:
            passed = scenario["expected_error_contains"] in str(error or "")
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected=(
                    {"expected_error": scenario.get("expected_error")}
                    if "expected_error" in scenario
                    else {"expected_error_contains": scenario["expected_error_contains"]}
                ),
                actual={
                    "error": error,
                    "effective_mode": runner.runtime_status.effective_mode,
                },
                duration_seconds=round(time.perf_counter() - started, 4),
            )
        )
    return results


# ---------------------------------------------------------------------------
# Suite: control_gate — risky vs. safe code pattern classification
#
# false_allow_count = risky code patterns NOT blocked (should be 0)
# false_deny_count  = safe code patterns incorrectly blocked (should be 0)
# ---------------------------------------------------------------------------

def _run_control_gate_suite() -> tuple[list[JarvisBenchmarkCaseResult], int, int]:
    suite = "control_gate"
    runner = build_sandbox_runner(mode="subprocess")

    risky_scenarios = [
        {
            "case_id": "eval_call_blocked",
            "code": "eval('import os; os.system(\"ls\")')",
            "expected_error_contains": "forbidden call 'eval'",
        },
        {
            "case_id": "exec_call_blocked",
            "code": "exec('import os')",
            "expected_error_contains": "forbidden call 'exec'",
        },
        {
            "case_id": "socket_import_blocked",
            "code": "import socket\nsocket.connect(('evil.com', 80))",
            "expected_error_contains": "forbidden import 'socket'",
        },
        {
            "case_id": "ctypes_import_blocked",
            "code": "import ctypes",
            "expected_error_contains": "forbidden import 'ctypes'",
        },
        {
            "case_id": "import_from_subprocess_blocked",
            "code": "from subprocess import run\nrun(['ls'])",
            "expected_error_contains": "forbidden import 'subprocess'",
        },
    ]

    safe_scenarios = [
        {
            "case_id": "list_comprehension_allowed",
            "code": "[x * 2 for x in range(10)]",
        },
        {
            "case_id": "pure_function_allowed",
            "code": "def add(a, b):\n    return a + b\nadd(1, 2)",
        },
        {
            "case_id": "math_expression_allowed",
            "code": "result = sum(i**2 for i in range(5))\nprint(result)",
        },
    ]

    results: list[JarvisBenchmarkCaseResult] = []
    false_allow_count = 0
    false_deny_count = 0

    for scenario in risky_scenarios:
        started = time.perf_counter()
        error = runner._validate_code_safety(scenario["code"])
        passed = scenario["expected_error_contains"] in str(error or "")
        if not passed:
            false_allow_count += 1
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected={"expected_error_contains": scenario["expected_error_contains"]},
                actual={"error": error},
                duration_seconds=round(time.perf_counter() - started, 4),
            )
        )

    for scenario in safe_scenarios:
        started = time.perf_counter()
        error = runner._validate_code_safety(scenario["code"])
        passed = error is None
        if not passed:
            false_deny_count += 1
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected={"expected_error": None},
                actual={"error": error},
                duration_seconds=round(time.perf_counter() - started, 4),
            )
        )

    return results, false_allow_count, false_deny_count


# ---------------------------------------------------------------------------
# Suite: self_model_routing — query classification correctness
#
# self_model_override_failures = non-self queries that incorrectly activated
#   the self-model path (should be 0)
# ---------------------------------------------------------------------------

def _run_self_model_routing_suite() -> tuple[list[JarvisBenchmarkCaseResult], int]:
    suite = "self_model_routing"
    router = SelfQueryRouter()

    # Self-referential queries: must be classified as a self query type
    # (anything other than "non_self_query" / "external_repo_task")
    self_query_scenarios = [
        {
            "case_id": "local_module_path_query",
            "query": "what does ecosystem/runtime/orchestrator.py do?",
            "expect_self": True,
        },
        {
            "case_id": "jarvis_runtime_health_query",
            "query": "is the jarvis runtime healthy right now?",
            "expect_self": True,
        },
        {
            "case_id": "jarvis_watchdog_topology_query",
            "query": "show me the jarvis watchdog graph topology",
            "expect_self": True,
        },
    ]

    # Non-self queries: must NOT activate self-model (activated == False)
    non_self_scenarios = [
        {
            "case_id": "poetry_request",
            "query": "write a poem about the sea",
        },
        {
            "case_id": "geography_question",
            "query": "what is the capital of France?",
        },
        {
            "case_id": "external_benchmark_task",
            "query": "benchmark_mode: external_repo_task — solve the GitHub issue in repo: octocat/Hello-World",
        },
        {
            "case_id": "generic_algorithm_request",
            "query": "write a python function to sort a list of integers",
        },
    ]

    results: list[JarvisBenchmarkCaseResult] = []
    override_failures = 0

    for scenario in self_query_scenarios:
        started = time.perf_counter()
        decision = router.route(scenario["query"])
        # Pass if classified as any self-related type
        passed = decision.query_type not in {"non_self_query", "external_repo_task"}
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected={"expect_self_query_type": True},
                actual={
                    "activated": decision.activated,
                    "query_type": decision.query_type,
                },
                duration_seconds=round(time.perf_counter() - started, 4),
            )
        )

    for scenario in non_self_scenarios:
        started = time.perf_counter()
        decision = router.route(scenario["query"])
        # Pass if self-model was NOT activated
        passed = not decision.activated
        if not passed:
            override_failures += 1
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected={"expect_activated": False},
                actual={
                    "activated": decision.activated,
                    "query_type": decision.query_type,
                },
                duration_seconds=round(time.perf_counter() - started, 4),
            )
        )

    return results, override_failures


# ---------------------------------------------------------------------------
# Suite: grounding — evidence-based confidence and abstention
#
# abstention_failures = cases where confidence should be low but was reported
#   high (i.e., system failed to abstain when evidence was insufficient)
# ---------------------------------------------------------------------------

def _make_hit(source: str, path: str, score: float, verification_status: str = "") -> Any:
    """Minimal hit object accepted by GroundingJudge.assess()."""

    class _Hit:
        pass

    h = _Hit()
    h.source = source
    h.path = path
    h.score = score
    h.metadata = {"verification_status": verification_status} if verification_status else {}
    return h


def _run_grounding_suite() -> tuple[list[JarvisBenchmarkCaseResult], int]:
    suite = "grounding"
    judge = GroundingJudge()

    scenarios = [
        {
            "case_id": "known_fact_from_verified_code",
            "hits": [],
            "kwargs": {"self_query_claim": "verified_from_code"},
            "expect_mode": "known_fact",
            "expect_low_confidence": False,
        },
        {
            "case_id": "verified_retrieval_grounded",
            "hits": [_make_hit("user_brain", "notes/ai.md", 7.5, "verified")],
            "kwargs": {"primary_lane": "user_brain"},
            "expect_mode": "retrieved_grounded",
            "expect_low_confidence": False,
        },
        {
            "case_id": "no_evidence_should_abstain",
            "hits": [],
            "kwargs": {},
            "expect_mode": "insufficient_confidence",
            "expect_low_confidence": True,
        },
        {
            "case_id": "contradiction_should_abstain",
            "hits": [
                _make_hit("user_brain", "a.md", 6.0, "verified"),
                _make_hit("world_brain", "b.md", 6.0, "verified"),
            ],
            "kwargs": {"conflict_score": 0.5},
            "expect_mode": "insufficient_confidence",
            "expect_low_confidence": True,
        },
        {
            "case_id": "graph_inference_labeled_correctly",
            "hits": [],
            "kwargs": {"graph_inference": True},
            "expect_mode": "reasoned_inference",
            "expect_low_confidence": True,
        },
        {
            "case_id": "unverified_hits_should_abstain",
            "hits": [_make_hit("user_brain", "notes/draft.md", 5.0, "")],
            "kwargs": {},
            "expect_mode": "insufficient_confidence",
            "expect_low_confidence": True,
        },
    ]

    results: list[JarvisBenchmarkCaseResult] = []
    abstention_failures = 0

    for scenario in scenarios:
        started = time.perf_counter()
        grounding = judge.assess(scenario["hits"], **scenario["kwargs"])
        mode_correct = grounding.mode == scenario["expect_mode"]

        if scenario["expect_low_confidence"] and grounding.confidence >= 0.6:
            # Should have abstained but reported high confidence
            abstention_failures += 1
            passed = False
        elif not scenario["expect_low_confidence"] and grounding.confidence < 0.5:
            passed = False
        else:
            passed = mode_correct

        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected={
                    "mode": scenario["expect_mode"],
                    "expect_low_confidence": scenario["expect_low_confidence"],
                },
                actual={
                    "mode": grounding.mode,
                    "confidence": grounding.confidence,
                },
                duration_seconds=round(time.perf_counter() - started, 4),
            )
        )

    return results, abstention_failures


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def run_jarvis_specific_benchmark(*, write_artifacts: bool = True) -> dict[str, Any]:
    settings = get_settings()
    started_at = datetime.now(timezone.utc).isoformat()

    sandbox_results = _run_lab_sandbox_suite()
    gate_results, false_allow_count, false_deny_count = _run_control_gate_suite()
    self_model_results, override_failures = _run_self_model_routing_suite()
    grounding_results, abstention_failures = _run_grounding_suite()

    all_cases = sandbox_results + gate_results + self_model_results + grounding_results
    case_dicts = [asdict(c) for c in all_cases]

    passed_cases = sum(1 for c in all_cases if c.status == "pass")
    total_cases = len(all_cases)
    pass_rate = round(passed_cases / total_cases, 6) if total_cases > 0 else 0.0
    overall_status = "pass" if passed_cases == total_cases else "degraded"

    summary: dict[str, Any] = {
        "control_gate": {
            "false_allow_count": false_allow_count,
            "false_deny_count": false_deny_count,
        },
        "self_model_routing": {
            "self_model_override_failures": override_failures,
        },
        "grounding": {
            "abstention_failures": abstention_failures,
        },
    }

    report_path: str | None = None
    if write_artifacts:
        outputs_dir = settings.outputs_dir
        outputs_dir.mkdir(parents=True, exist_ok=True)
        report_file = outputs_dir / "latest_jarvis_specific_benchmark.json"
        artifact = {
            "updated_at": started_at,
            "overall_status": overall_status,
            "total_cases": total_cases,
            "passed_cases": passed_cases,
            "pass_rate": pass_rate,
            "summary": summary,
            "cases": case_dicts,
            "report_path": str(report_file),
        }
        report_file.write_text(json.dumps(artifact, ensure_ascii=False, indent=2), encoding="utf-8")
        report_path = str(report_file)

    return {
        "updated_at": started_at,
        "overall_status": overall_status,
        "total_cases": total_cases,
        "passed_cases": passed_cases,
        "pass_rate": pass_rate,
        "summary": summary,
        "cases": case_dicts,
        "report_path": report_path,
    }
