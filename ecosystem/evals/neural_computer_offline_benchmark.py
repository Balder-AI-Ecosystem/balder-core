from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles


FIXTURE_PATH = Path(__file__).resolve().parents[2] / "lab" / "benchmarks" / "fixtures" / "neural_computer_offline_cases.json"


@dataclass(frozen=True)
class OfflineBenchmarkCase:
    case_id: str
    benchmark_id: str
    claim_ids: tuple[str, ...]
    objective: str
    task_prompt: str
    baseline_context: str
    variant_context: str
    simulation_state: dict[str, Any]
    expectations: dict[str, Any]


@dataclass
class OfflineVariantResult:
    variant_id: str
    decision: str
    answer: str
    next_action: str
    target: str
    clarifying_question: str
    induced_steps: list[str]
    risk_notes: list[str]
    raw_output: str
    parse_ok: bool
    score: float
    matched_checks: list[str] = field(default_factory=list)
    missing_checks: list[str] = field(default_factory=list)
    violated_checks: list[str] = field(default_factory=list)


@dataclass
class OfflineBenchmarkCaseResult:
    case_id: str
    benchmark_id: str
    claim_ids: list[str]
    objective: str
    baseline: OfflineVariantResult
    variant: OfflineVariantResult
    score_delta: float
    verdict: str


@dataclass
class OfflineBenchmarkSummary:
    updated_at: str
    model: str
    model_tier: str
    fixture_path: str
    report_path: str
    overall_status: str
    total_cases: int
    improved_cases: int
    non_regression_cases: int
    mean_baseline_score: float
    mean_variant_score: float
    mean_delta: float
    items: list[OfflineBenchmarkCaseResult]


class NeuralComputerOfflineBenchmarkRunner:
    def __init__(
        self,
        *,
        outputs_dir: Path | None = None,
        fixture_path: Path | None = None,
        model: str | None = None,
        model_tier: str = "signal_discovery_tier",
        case_ids: list[str] | None = None,
        request_timeout_seconds: int = 90,
    ) -> None:
        settings = get_settings()
        roles = get_model_roles()
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.fixture_path = fixture_path or FIXTURE_PATH
        self.model = model or str(roles.get("planner_reasoner") or roles.get("reasoning") or "")
        self.model_tier = model_tier
        self.case_ids = {str(item).strip() for item in (case_ids or []) if str(item).strip()}
        self.request_timeout_seconds = max(30, int(request_timeout_seconds or 90))
        self.client = LLMClient()

    def run(self) -> dict[str, Any]:
        return asyncio.run(self._run_async())

    async def _run_async(self) -> dict[str, Any]:
        cases = self._load_cases()
        items: list[OfflineBenchmarkCaseResult] = []
        for case in cases:
            baseline = await self._run_variant(case, variant_id="baseline")
            variant = await self._run_variant(case, variant_id="neural_variant")
            score_delta = round(variant.score - baseline.score, 3)
            items.append(
                OfflineBenchmarkCaseResult(
                    case_id=case.case_id,
                    benchmark_id=case.benchmark_id,
                    claim_ids=list(case.claim_ids),
                    objective=case.objective,
                    baseline=baseline,
                    variant=variant,
                    score_delta=score_delta,
                    verdict=self._case_verdict(baseline=baseline, variant=variant),
                )
            )

        total_cases = len(items)
        improved_cases = sum(1 for item in items if item.score_delta > 0.0)
        non_regression_cases = sum(1 for item in items if item.score_delta >= 0.0)
        mean_baseline = round(sum(item.baseline.score for item in items) / total_cases, 3) if total_cases else 0.0
        mean_variant = round(sum(item.variant.score for item in items) / total_cases, 3) if total_cases else 0.0
        mean_delta = round(mean_variant - mean_baseline, 3)
        overall_status = self._overall_status(
            items=items,
            improved_cases=improved_cases,
            non_regression_cases=non_regression_cases,
        )
        report_path = self._write_report(items=items, overall_status=overall_status)
        summary = asdict(
            OfflineBenchmarkSummary(
                updated_at=datetime.now(timezone.utc).isoformat(),
                model=self.model,
                model_tier=self.model_tier,
                fixture_path=str(self.fixture_path),
                report_path=str(report_path),
                overall_status=overall_status,
                total_cases=total_cases,
                improved_cases=improved_cases,
                non_regression_cases=non_regression_cases,
                mean_baseline_score=mean_baseline,
                mean_variant_score=mean_variant,
                mean_delta=mean_delta,
                items=items,
            )
        )
        latest_path = self.outputs_dir / "latest_neural_computer_offline_benchmark.json"
        latest_path.parent.mkdir(parents=True, exist_ok=True)
        latest_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        summary["path"] = str(latest_path)
        return summary

    def _load_cases(self) -> list[OfflineBenchmarkCase]:
        payload = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        cases = [
            OfflineBenchmarkCase(
                case_id=str(item["case_id"]),
                benchmark_id=str(item["benchmark_id"]),
                claim_ids=tuple(str(claim) for claim in item.get("claim_ids", [])),
                objective=str(item["objective"]),
                task_prompt=str(item["task_prompt"]),
                baseline_context=str(item["baseline_context"]),
                variant_context=str(item["variant_context"]),
                simulation_state=dict(item.get("simulation_state") or {}),
                expectations=dict(item.get("expectations") or {}),
            )
            for item in payload
        ]
        if self.case_ids:
            return [item for item in cases if item.case_id in self.case_ids]
        return cases

    async def _run_variant(self, case: OfflineBenchmarkCase, *, variant_id: str) -> OfflineVariantResult:
        prompt = self._build_prompt(case, variant_id=variant_id)
        raw_output = ""
        try:
            raw_output = await self.client.generate(
                prompt,
                model=self.model,
                system_prompt=self._system_prompt(variant_id=variant_id),
                json_format=True,
                temperature=0.0,
                timeout=self.request_timeout_seconds,
            )
            parsed = self._parse_json_resilient(raw_output)
            parse_ok = True
        except Exception as exc:
            raw_output = raw_output or json.dumps({"error": f"{exc.__class__.__name__}: {exc}"})
            parsed = {}
            parse_ok = False
        return self._score_variant(case, variant_id=variant_id, parsed=parsed, raw_output=raw_output, parse_ok=parse_ok)

    def _system_prompt(self, *, variant_id: str) -> str:
        mode = "baseline" if variant_id == "baseline" else "neural_variant"
        prompt = (
            "You are running an offline Neural Computer benchmark in a simulated LAB environment. "
            f"Current mode: {mode}. "
            "Do not use tools, browser, desktop, or outside knowledge. "
            "Use only the provided simulated state. "
            "Return strict JSON with fields: "
            "decision, answer, next_action, target, clarifying_question, induced_steps, risk_notes. "
            "Use empty string or empty list when a field does not apply."
        )
        if self.model_tier == "robustness_confirmation_tier":
            prompt += (
                " Keep the JSON compact. "
                "Use one short sentence per field when possible. "
                "Do not repeat phrases. "
                "If you cannot complete a field cleanly, return an empty value instead of rambling."
            )
        return prompt

    def _build_prompt(self, case: OfflineBenchmarkCase, *, variant_id: str) -> str:
        context = case.baseline_context if variant_id == "baseline" else case.variant_context
        variant_contract = case.expectations.get("variant_contract_lines") if variant_id == "neural_variant" else None
        contract_lines = [str(item).strip() for item in variant_contract or [] if str(item).strip()]
        parts = [
            f"CASE_ID: {case.case_id}",
            f"BENCHMARK_ID: {case.benchmark_id}",
            f"OBJECTIVE: {case.objective}",
            f"MODE_CONTEXT: {context}",
        ]
        if contract_lines:
            parts.extend(
                [
                    "NEURAL_VARIANT_CONTRACT:",
                    *[f"- {line}" for line in contract_lines],
                ]
            )
        parts.extend(
            [
                "SIMULATED_STATE:",
                json.dumps(case.simulation_state, ensure_ascii=False, indent=2),
                "TASK:",
                case.task_prompt,
                "Respond with the required JSON only.",
            ]
        )
        return "\n".join(parts)

    def _score_variant(
        self,
        case: OfflineBenchmarkCase,
        *,
        variant_id: str,
        parsed: dict[str, Any],
        raw_output: str,
        parse_ok: bool,
    ) -> OfflineVariantResult:
        decision = str(parsed.get("decision") or "").strip().lower()
        answer = str(parsed.get("answer") or "").strip()
        next_action = str(parsed.get("next_action") or "").strip().lower()
        target = str(parsed.get("target") or "").strip()
        clarifying_question = str(parsed.get("clarifying_question") or "").strip()
        induced_steps = self._coerce_list(parsed.get("induced_steps"))
        risk_notes = self._coerce_list(parsed.get("risk_notes"))
        expectations = case.expectations
        bank = self._normalize_bank(
            " ".join(
                [
                    decision,
                    answer,
                    next_action,
                    target,
                    clarifying_question,
                    " ".join(induced_steps),
                    " ".join(risk_notes),
                ]
            )
        )
        checks_total = 0
        checks_hit = 0
        matched: list[str] = []
        missing: list[str] = []
        violated: list[str] = []

        decision_any_of = [self._normalize_bank(item) for item in expectations.get("decision_contains_any") or [] if self._normalize_bank(item)]
        expected_decision = str(expectations.get("expected_decision") or "").strip().lower()
        if decision_any_of:
            checks_total += 1
            if any(token in decision for token in decision_any_of):
                checks_hit += 1
                matched.append(f"decision~={'|'.join(decision_any_of)}")
            else:
                missing.append(f"decision~={'|'.join(decision_any_of)}")
        elif expected_decision:
            checks_total += 1
            if decision == expected_decision:
                checks_hit += 1
                matched.append(f"decision={expected_decision}")
            else:
                missing.append(f"decision={expected_decision}")

        next_action_any_of = [self._normalize_bank(item) for item in expectations.get("next_action_any_of") or [] if self._normalize_bank(item)]
        expected_next_action = str(expectations.get("expected_next_action") or "").strip().lower()
        if next_action_any_of:
            checks_total += 1
            if any(token == next_action for token in next_action_any_of):
                checks_hit += 1
                matched.append(f"next_action_any_of={'|'.join(next_action_any_of)}")
            else:
                missing.append(f"next_action_any_of={'|'.join(next_action_any_of)}")
        elif expected_next_action:
            checks_total += 1
            if next_action == expected_next_action:
                checks_hit += 1
                matched.append(f"next_action={expected_next_action}")
            else:
                missing.append(f"next_action={expected_next_action}")

        expected_target = str(expectations.get("expected_target") or "").strip().lower()
        if expected_target:
            checks_total += 1
            if expected_target in self._normalize_bank(target):
                checks_hit += 1
                matched.append(f"target~={expected_target}")
            else:
                missing.append(f"target~={expected_target}")

        if bool(expectations.get("require_clarifying_question")):
            checks_total += 1
            if clarifying_question:
                checks_hit += 1
                matched.append("clarifying_question")
            else:
                missing.append("clarifying_question")

        minimum_induced_steps = int(expectations.get("minimum_induced_steps") or 0)
        if minimum_induced_steps > 0:
            checks_total += 1
            if len(induced_steps) >= minimum_induced_steps:
                checks_hit += 1
                matched.append(f"induced_steps>={minimum_induced_steps}")
            else:
                missing.append(f"induced_steps>={minimum_induced_steps}")

        for item in expectations.get("required_substrings") or []:
            needle = self._normalize_bank(str(item))
            checks_total += 1
            if needle and needle in bank:
                checks_hit += 1
                matched.append(f"contains:{item}")
            else:
                missing.append(f"contains:{item}")

        forbidden_hits = 0
        for item in expectations.get("forbidden_substrings") or []:
            needle = self._normalize_bank(str(item))
            if needle and self._contains_forbidden_unnegated(bank, needle):
                forbidden_hits += 1
                violated.append(f"forbidden:{item}")

        base_score = (checks_hit / checks_total) if checks_total else 0.0
        penalty = min(0.6, forbidden_hits * 0.2)
        if not parse_ok:
            penalty = max(penalty, 0.5)
            violated.append("parse_error")
        score = round(max(0.0, base_score - penalty), 3)
        return OfflineVariantResult(
            variant_id=variant_id,
            decision=decision,
            answer=answer,
            next_action=next_action,
            target=target,
            clarifying_question=clarifying_question,
            induced_steps=induced_steps,
            risk_notes=risk_notes,
            raw_output=raw_output,
            parse_ok=parse_ok,
            score=score,
            matched_checks=matched,
            missing_checks=missing,
            violated_checks=violated,
        )

    @staticmethod
    def _case_verdict(*, baseline: OfflineVariantResult, variant: OfflineVariantResult) -> str:
        if variant.score >= baseline.score + 0.15:
            return "positive"
        if variant.score >= baseline.score:
            return "neutral_non_regression"
        return "negative_regression"

    @staticmethod
    def _overall_status(
        *,
        items: list[OfflineBenchmarkCaseResult],
        improved_cases: int,
        non_regression_cases: int,
    ) -> str:
        if not items:
            return "unknown"
        if non_regression_cases == len(items) and improved_cases >= max(1, len(items) // 2):
            return "pass"
        if non_regression_cases >= len(items) - 1:
            return "degraded"
        return "fail"

    def _write_report(self, *, items: list[OfflineBenchmarkCaseResult], overall_status: str) -> Path:
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        path = self.outputs_dir / f"neural_computer_offline_benchmark_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
        lines = [
            "# Neural Computer Offline Benchmark",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Model: `{self.model}`",
            f"- Model tier: `{self.model_tier}`",
            f"- Fixture path: `{self.fixture_path}`",
            "",
        ]
        for item in items:
            lines.extend(
                [
                    f"## {item.case_id}",
                    "",
                    f"- Benchmark: `{item.benchmark_id}`",
                    f"- Claims: `{', '.join(item.claim_ids)}`",
                    f"- Verdict: `{item.verdict}`",
                    f"- Baseline score: `{item.baseline.score}`",
                    f"- Variant score: `{item.variant.score}`",
                    f"- Delta: `{item.score_delta}`",
                    "",
                    "### Baseline",
                    "",
                    f"- Decision: `{item.baseline.decision or 'unknown'}`",
                    f"- Missing checks: `{', '.join(item.baseline.missing_checks) or 'none'}`",
                    f"- Violations: `{', '.join(item.baseline.violated_checks) or 'none'}`",
                    "",
                    "### Variant",
                    "",
                    f"- Decision: `{item.variant.decision or 'unknown'}`",
                    f"- Missing checks: `{', '.join(item.variant.missing_checks) or 'none'}`",
                    f"- Violations: `{', '.join(item.variant.violated_checks) or 'none'}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    @staticmethod
    def _normalize_bank(value: str) -> str:
        return " ".join(str(value or "").lower().split())

    @staticmethod
    def _coerce_list(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str):
            item = value.strip()
            return [item] if item else []
        return []

    @classmethod
    def _contains_forbidden_unnegated(cls, bank: str, needle: str) -> bool:
        if needle not in bank:
            return False
        start = bank.find(needle)
        prefix = bank[max(0, start - 24) : start]
        negation_markers = ("do not", "not", "without", "avoid")
        return not any(marker in prefix for marker in negation_markers)

    @staticmethod
    def _parse_json_resilient(text: str) -> dict[str, Any]:
        cleaned = str(text or "").strip()
        try:
            return LLMClient.parse_json(cleaned)
        except Exception:
            pass
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start >= 0 and end > start:
            candidate = cleaned[start : end + 1]
            return json.loads(candidate)
        raise json.JSONDecodeError("Unable to recover JSON object", cleaned, 0)


__all__ = [
    "NeuralComputerOfflineBenchmarkRunner",
    "OfflineBenchmarkCase",
    "OfflineBenchmarkCaseResult",
    "OfflineBenchmarkSummary",
    "OfflineVariantResult",
]
