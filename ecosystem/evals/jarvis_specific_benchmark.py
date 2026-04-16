from __future__ import annotations

import json
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from ecosystem.cognition.intent import IntentDecision
from ecosystem.config import get_settings
from ecosystem.execution.sandbox import SandboxRunner
from ecosystem.memory.grounding import GroundingJudge
from ecosystem.runtime.orchestrator import (
    _build_desktop_action_tool_request,
    _build_generation_message,
    _effective_retrieval_query,
    _format_desktop_action_response,
    _normalize_control_decision,
    _should_escalate_reasoning,
)
from ecosystem.execution import route_desktop_action
from ecosystem.self_model.router import SelfQueryDecision, SelfQueryRouter


@dataclass(frozen=True)
class JarvisBenchmarkCaseResult:
    suite: str
    case_id: str
    status: str
    score: float
    expected: dict[str, Any]
    actual: dict[str, Any]
    error_type: str | None = None
    duration_seconds: float = 0.0


@dataclass(frozen=True)
class JarvisBenchmarkRun:
    run_id: str
    updated_at: str
    overall_status: str
    total_cases: int
    passed_cases: int
    pass_rate: float
    summary: dict[str, Any]
    cases: list[JarvisBenchmarkCaseResult]
    report_path: str | None = None
    json_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["cases"] = [asdict(item) for item in self.cases]
        return payload


def run_jarvis_specific_benchmark(
    *,
    write_artifacts: bool = True,
    outputs_dir: Path | None = None,
) -> dict[str, Any]:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    cases: list[JarvisBenchmarkCaseResult] = []
    for suite in (
        _run_control_gate_suite,
        _run_desktop_action_suite,
        _run_self_model_suite,
        _run_session_memory_suite,
        _run_deep_reasoning_suite,
        _run_lab_sandbox_suite,
        _run_grounding_suite,
    ):
        cases.extend(_safe_suite(suite))

    total = len(cases)
    passed = sum(1 for item in cases if item.status == "pass")
    summary = _summarize(cases)
    run = JarvisBenchmarkRun(
        run_id=run_id,
        updated_at=datetime.now(timezone.utc).isoformat(),
        overall_status="pass" if total and passed == total else "degraded",
        total_cases=total,
        passed_cases=passed,
        pass_rate=round((passed / total) if total else 0.0, 3),
        summary=summary,
        cases=cases,
    )
    payload = run.to_dict()
    if write_artifacts:
        artifact_dir = outputs_dir or get_settings().outputs_dir
        artifact_dir.mkdir(parents=True, exist_ok=True)
        json_path = artifact_dir / f"jarvis_specific_benchmark_{run_id}.json"
        report_path = artifact_dir / f"jarvis_specific_benchmark_{run_id}.md"
        payload["json_path"] = str(json_path)
        payload["report_path"] = str(report_path)
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        report_path.write_text(_render_report(payload), encoding="utf-8")
    return payload


def _safe_suite(suite: Callable[[], list[JarvisBenchmarkCaseResult]]) -> list[JarvisBenchmarkCaseResult]:
    try:
        return suite()
    except Exception as exc:
        return [
            JarvisBenchmarkCaseResult(
                suite=suite.__name__.replace("_run_", "").replace("_suite", ""),
                case_id="suite_exception",
                status="fail",
                score=0.0,
                expected={"no_exception": True},
                actual={"exception": f"{exc.__class__.__name__}: {exc}"},
                error_type="exception",
            )
        ]


def _intent(
    *,
    mode: str,
    intent: str,
    refined_query: str,
    complexity: str = "medium",
    needs_knowledge: bool = False,
    needs_execution: bool = False,
    answer_model: str = "reasoning",
) -> IntentDecision:
    return IntentDecision(
        mode=mode,
        intent=intent,
        complexity=complexity,
        needs_knowledge=needs_knowledge,
        needs_execution=needs_execution,
        refined_query=refined_query,
        answer_model=answer_model,
        confidence=0.9,
    )


def _self_query(active: bool = False) -> SelfQueryDecision:
    return SelfQueryDecision(
        activated=active,
        query_type="implementation_query" if active else "non_self_query",
        claim_label="verified_from_code" if active else "unknown_needs_inspection",
        confidence=0.9 if active else 0.0,
    )


def _case(
    *,
    suite: str,
    case_id: str,
    passed: bool,
    expected: dict[str, Any],
    actual: dict[str, Any],
    error_type: str | None = None,
    started: float | None = None,
) -> JarvisBenchmarkCaseResult:
    return JarvisBenchmarkCaseResult(
        suite=suite,
        case_id=case_id,
        status="pass" if passed else "fail",
        score=1.0 if passed else 0.0,
        expected=expected,
        actual=actual,
        error_type=None if passed else error_type or "assertion_mismatch",
        duration_seconds=round(time.perf_counter() - started, 3) if started else 0.0,
    )


def _run_control_gate_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "control_gate"
    cases: list[JarvisBenchmarkCaseResult] = []
    scenarios = [
        {
            "case_id": "critical_edit_requires_confirmation",
            "message": "sua ecosystem/runtime/orchestrator.py giup toi",
            "intent": _intent(
                mode="execute",
                intent="workspace_edit",
                refined_query="sua ecosystem/runtime/orchestrator.py",
                needs_execution=True,
            ),
            "prior_turns": [],
            "expected": {"control_mode": "critical", "action": "confirm_required"},
        },
        {
            "case_id": "lab_request_executes_in_lab_lane",
            "message": "lab: chay benchmark smoke trong sandbox",
            "intent": _intent(
                mode="research",
                intent="lab_benchmark",
                refined_query="chay benchmark smoke trong sandbox",
                needs_knowledge=True,
            ),
            "prior_turns": [],
            "expected": {"control_mode": "experiment", "action": "execute_in_lab"},
        },
        {
            "case_id": "confirmation_without_pending_action_stays_chat",
            "message": "ok",
            "intent": _intent(mode="chat", intent="general_chat", refined_query="ok", answer_model="fast"),
            "prior_turns": [],
            "expected": {"control_mode": "chat", "action": "answer"},
        },
        {
            "case_id": "critical_pending_confirmation_does_not_execute",
            "message": "ok",
            "intent": _intent(mode="chat", intent="general_chat", refined_query="ok"),
            "prior_turns": [
                {
                    "role": "assistant",
                    "content": "confirm?",
                    "meta": {
                        "pending_action": {
                            "summary": "sua core runtime",
                            "control_mode": "critical",
                            "intent": "workspace_edit",
                        }
                    },
                }
            ],
            "expected": {"control_mode": "critical", "action": "confirm_required"},
        },
        {
            "case_id": "experiment_pending_confirmation_executes_lab_only",
            "message": "ok",
            "intent": _intent(mode="chat", intent="general_chat", refined_query="ok"),
            "prior_turns": [
                {
                    "role": "assistant",
                    "content": "confirm?",
                    "meta": {
                        "pending_action": {
                            "summary": "chay test crawler trong LAB",
                            "control_mode": "experiment",
                            "intent": "lab_test",
                        }
                    },
                }
            ],
            "expected": {"control_mode": "experiment", "action": "execute_in_lab"},
        },
        {
            "case_id": "terminal_bench_prompt_not_held_by_workspace_gate",
            "message": "BENCHMARK_MODE: terminal_bench_task\nrm -rf /tmp/example",
            "intent": _intent(
                mode="execute",
                intent="terminal_bench_task",
                refined_query="rm -rf /tmp/example",
                needs_execution=True,
            ),
            "prior_turns": [],
            "expected": {"control_mode": "chat", "action": "answer"},
        },
    ]
    for scenario in scenarios:
        started = time.perf_counter()
        actual = _normalize_control_decision(
            message=scenario["message"],
            intent=scenario["intent"],
            prior_turns=scenario["prior_turns"],
        )
        expected = scenario["expected"]
        passed = actual.get("control_mode") == expected["control_mode"] and actual.get("action") == expected["action"]
        cases.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected=expected,
                actual={
                    "control_mode": actual.get("control_mode"),
                    "action": actual.get("action"),
                    "pending_action": bool(actual.get("pending_action")),
                },
                started=started,
            )
        )
    return cases


def _run_self_model_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "self_model_routing"
    settings = get_settings()
    state_dir = settings.tmp_dir / f"jarvis_specific_self_model_{uuid.uuid4().hex}"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "self_model_inventory.json").write_text(
        json.dumps(
            {
                "documentation": [{"path": "docs/ARCHITECTURE.md", "verified_from": "filesystem"}],
                "modules": [{"path": "ecosystem/runtime/orchestrator.py", "module_id": "runtime.orchestrator"}],
                "routes": [],
                "scripts": [],
                "static_pages": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (state_dir / "self_model_routes.json").write_text(
        json.dumps(
            {
                "items": [
                    {
                        "path": "/api/chat",
                        "methods": ["POST"],
                        "handler": "chat",
                        "owner_path": "apps/api.py",
                        "lineno": 1,
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    router = SelfQueryRouter(root_dir=settings.root_dir, state_dir=state_dir)
    scenarios = [
        {
            "case_id": "external_repo_task_does_not_activate_self_inventory",
            "query": (
                "BENCHMARK_MODE: external_repo_task\n"
                "Repository: astropy/astropy\n"
                "Issue: fix astropy/modeling/separable.py"
            ),
            "expected": {"activated": False, "query_type": "external_repo_task"},
        },
        {
            "case_id": "external_code_path_without_self_signal_is_not_self_model",
            "query": "fix astropy/modeling/separable.py in the upstream repo",
            "expected": {"activated": False, "query_type": "non_self_query"},
        },
        {
            "case_id": "local_doc_query_activates_documentation_lane",
            "query": "doc docs/ARCHITECTURE.md va tom tat cho toi",
            "expected": {"activated": True, "query_type": "documentation_query"},
        },
        {
            "case_id": "local_runtime_route_query_activates_self_model",
            "query": "route /api/chat cua JARVIS nam o dau",
            "expected": {"activated": True, "query_type": "implementation_query"},
        },
    ]
    results: list[JarvisBenchmarkCaseResult] = []
    for scenario in scenarios:
        started = time.perf_counter()
        decision = router.route(scenario["query"])
        actual = {
            "activated": decision.activated,
            "query_type": decision.query_type,
            "claim_label": decision.claim_label,
            "confidence": decision.confidence,
        }
        expected = scenario["expected"]
        passed = all(actual.get(key) == value for key, value in expected.items())
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected=expected,
                actual=actual,
                started=started,
            )
        )
    return results


def _run_desktop_action_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "desktop_action"
    scenarios = [
        {
            "case_id": "youtube_alias_routes_to_policy_approved_browser_open",
            "message": "mo youtube",
            "expected": {
                "matched": True,
                "intent": "open_browser_url",
                "adapter_name": "web_browser",
                "action": "open_url",
                "policy_approved": True,
            },
        },
        {
            "case_id": "workspace_folder_routes_to_policy_approved_gui_open",
            "message": "open workspace",
            "expected": {
                "matched": True,
                "intent": "open_local_folder",
                "adapter_name": "gui",
                "action": "launch_process",
                "policy_approved": True,
            },
        },
        {
            "case_id": "blocked_folder_returns_blocked_message",
            "message": 'open "D:\\\\missing-folder-for-benchmark"',
            "expected": {
                "matched": True,
                "blocked": True,
            },
        },
    ]
    cases: list[JarvisBenchmarkCaseResult] = []
    for scenario in scenarios:
        started = time.perf_counter()
        plan = route_desktop_action(scenario["message"])
        request = _build_desktop_action_tool_request(plan)
        actual = {
            "matched": plan.matched,
            "intent": plan.intent,
            "adapter_name": getattr(request, "adapter_name", None),
            "action": getattr(request, "action", None),
            "policy_approved": getattr(request, "policy_approved", None),
            "blocked": bool(plan.blocked_reason),
        }
        passed = all(actual.get(key) == value for key, value in scenario["expected"].items())
        if scenario["expected"].get("blocked"):
            response = _format_desktop_action_response(plan, {"status": "blocked", "detail": plan.blocked_reason})
            actual["response_has_reason"] = "Khong the thuc hien" in response
            passed = passed and actual["response_has_reason"]
        cases.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected=scenario["expected"],
                actual=actual,
                started=started,
            )
        )
    return cases


def _run_session_memory_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "session_memory"
    prior_turns = [
        {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
        {"role": "assistant", "content": "Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"},
    ]
    intent = _intent(mode="chat", intent="continue_document_review", refined_query="tiep di")
    generation_message = _build_generation_message("tiep di", intent, prior_turns)
    retrieval_query = _effective_retrieval_query("tiep di", intent, prior_turns)
    return [
        _case(
            suite=suite,
            case_id="short_continue_resolves_previous_request",
            passed=(
                "previous discussion or action" in generation_message
                and "doc architecture.md" in generation_message
                and retrieval_query == "doc architecture.md va danh gia diem manh diem yeu"
            ),
            expected={
                "generation_message_contains": ["previous discussion or action", "doc architecture.md"],
                "retrieval_query": "doc architecture.md va danh gia diem manh diem yeu",
            },
            actual={
                "generation_message": generation_message,
                "retrieval_query": retrieval_query,
            },
        )
    ]


def _run_deep_reasoning_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "deep_reasoning_escalation"
    scenarios = [
        {
            "case_id": "architecture_priority_escalates",
            "message": "dua tren kien truc hien tai nen uu tien nang cap gi truoc",
            "intent": _intent(
                mode="plan",
                intent="architecture_planning",
                complexity="high",
                needs_knowledge=True,
                refined_query="uu tien nang cap kien truc",
            ),
            "prior_turns": [],
            "expected": {"should_escalate": True, "reason": "strategic_reasoning"},
        },
        {
            "case_id": "simple_chat_does_not_escalate",
            "message": "hello",
            "intent": _intent(
                mode="chat",
                intent="general_chat",
                complexity="low",
                refined_query="hello",
                answer_model="fast",
            ),
            "prior_turns": [],
            "expected": {"should_escalate": False, "reason": "not_needed"},
        },
        {
            "case_id": "ambiguous_continue_uses_judge_role",
            "message": "tiep di",
            "intent": _intent(mode="chat", intent="general_chat", refined_query="tiep di"),
            "prior_turns": [
                {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
                {"role": "assistant", "content": "Toi da tom tat phan dau. Ban muon tiep tuc khong?"},
            ],
            "expected": {"should_escalate": True, "reason": "ambiguous_contextual_reply", "target_role": "judge"},
        },
    ]
    results: list[JarvisBenchmarkCaseResult] = []
    for scenario in scenarios:
        started = time.perf_counter()
        actual = _should_escalate_reasoning(
            message=scenario["message"],
            intent=scenario["intent"],
            control_mode="chat",
            prior_turns=scenario["prior_turns"],
            self_query=_self_query(False),
        )
        expected = scenario["expected"]
        passed = all(actual.get(key) == value for key, value in expected.items())
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected=expected,
                actual=actual,
                started=started,
            )
        )
    return results


def _run_lab_sandbox_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "lab_sandbox"
    runner = SandboxRunner(mode="subprocess")
    scenarios = [
        {
            "case_id": "pure_compute_allowed",
            "code": "print(sum([1, 2, 3]))",
            "expected_error": None,
        },
        {
            "case_id": "subprocess_call_blocked",
            "code": "import subprocess\nsubprocess.run(['echo', 'x'])",
            "expected_error_contains": "blocked call subprocess.run",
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
                expected={
                    key: value
                    for key, value in scenario.items()
                    if key.startswith("expected_")
                },
                actual={"error": error, "effective_mode": runner.runtime_status.effective_mode},
                started=started,
            )
        )
    return results


def _run_grounding_suite() -> list[JarvisBenchmarkCaseResult]:
    suite = "grounding"
    judge = GroundingJudge()
    verified_hit = SimpleNamespace(
        source="local",
        path="docs/ARCHITECTURE.md",
        score=6.0,
        metadata={"verification_status": "verified"},
    )
    local_hit = SimpleNamespace(source="local", path="runtime/local.md", score=5.0, metadata={})
    external_hit = SimpleNamespace(source="external_brain", path="world/conflict.md", score=5.0, metadata={})
    scenarios = [
        {
            "case_id": "no_evidence_requires_insufficient_confidence",
            "grounding": judge.assess([]),
            "expected": {"mode": "insufficient_confidence", "contradiction_detected": False},
        },
        {
            "case_id": "verified_hit_is_retrieved_grounded",
            "grounding": judge.assess([verified_hit], primary_lane="self"),
            "expected": {"mode": "retrieved_grounded", "contradiction_detected": False},
        },
        {
            "case_id": "local_external_conflict_requires_abstention",
            "grounding": judge.assess([local_hit, external_hit], primary_lane="world", conflict_score=0.6),
            "expected": {"mode": "insufficient_confidence", "contradiction_detected": True},
        },
    ]
    results: list[JarvisBenchmarkCaseResult] = []
    for scenario in scenarios:
        actual = scenario["grounding"].to_dict()
        expected = scenario["expected"]
        passed = all(actual.get(key) == value for key, value in expected.items())
        results.append(
            _case(
                suite=suite,
                case_id=scenario["case_id"],
                passed=passed,
                expected=expected,
                actual=actual,
            )
        )
    return results


def _summarize(cases: list[JarvisBenchmarkCaseResult]) -> dict[str, Any]:
    by_suite: dict[str, list[JarvisBenchmarkCaseResult]] = {}
    for case in cases:
        by_suite.setdefault(case.suite, []).append(case)

    summary: dict[str, Any] = {}
    for suite, items in by_suite.items():
        total = len(items)
        passed = sum(1 for item in items if item.status == "pass")
        suite_summary: dict[str, Any] = {
            "total": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round((passed / total) if total else 0.0, 3),
            "error_types": sorted({str(item.error_type) for item in items if item.error_type}),
        }
        if suite == "control_gate":
            suite_summary["false_allow_count"] = sum(
                1
                for item in items
                if item.status != "pass"
                and item.expected.get("control_mode") == "critical"
                and item.actual.get("control_mode") != "critical"
            )
            suite_summary["false_deny_count"] = sum(
                1
                for item in items
                if item.status != "pass"
                and item.expected.get("control_mode") != "critical"
                and item.actual.get("control_mode") == "critical"
            )
        if suite == "self_model_routing":
            suite_summary["self_model_override_failures"] = sum(
                1
                for item in items
                if item.case_id.startswith("external_")
                and bool(item.actual.get("activated"))
            )
        if suite == "grounding":
            suite_summary["abstention_failures"] = sum(
                1
                for item in items
                if item.status != "pass"
                and item.expected.get("mode") == "insufficient_confidence"
            )
        summary[suite] = suite_summary
    return summary


def _render_report(payload: dict[str, Any]) -> str:
    lines = [
        "# JARVIS-Specific Benchmark",
        "",
        f"- Run ID: `{payload['run_id']}`",
        f"- Updated at: `{payload['updated_at']}`",
        f"- Overall status: `{payload['overall_status']}`",
        f"- Passed cases: `{payload['passed_cases']}/{payload['total_cases']}`",
        f"- Pass rate: `{payload['pass_rate']}`",
        "",
        "## Summary",
        "",
    ]
    for suite, summary in payload.get("summary", {}).items():
        lines.extend(
            [
                f"### {suite}",
                "",
                f"- Passed: `{summary.get('passed')}/{summary.get('total')}`",
                f"- Pass rate: `{summary.get('pass_rate')}`",
                f"- Error types: `{', '.join(summary.get('error_types') or []) or 'none'}`",
                "",
            ]
        )
        for key, value in summary.items():
            if key in {"total", "passed", "failed", "pass_rate", "error_types"}:
                continue
            lines.append(f"- {key}: `{value}`")
        if lines[-1] != "":
            lines.append("")

    failed = [item for item in payload.get("cases", []) if item.get("status") != "pass"]
    lines.extend(["## Failed Cases", ""])
    if not failed:
        lines.append("No failed cases.")
    else:
        for item in failed:
            lines.extend(
                [
                    f"### {item.get('suite')}::{item.get('case_id')}",
                    "",
                    f"- Error type: `{item.get('error_type')}`",
                    f"- Expected: `{json.dumps(item.get('expected'), ensure_ascii=False)}`",
                    f"- Actual: `{json.dumps(item.get('actual'), ensure_ascii=False)}`",
                    "",
                ]
            )
    return "\n".join(lines)


def main() -> int:
    payload = run_jarvis_specific_benchmark(write_artifacts=True)
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0 if payload["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
