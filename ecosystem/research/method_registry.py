from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.research.taxonomy import classify_method


SLUG_RE = re.compile(r"[^a-z0-9]+")


@dataclass
class MethodCard:
    method_id: str
    name: str
    category: str
    problem_it_solves: str
    mathematical_why: str
    mechanism: str
    requirements: list[str]
    cost_profile: str
    risk_profile: str
    fit_for_jarvis: str
    evidence: dict[str, Any]


@dataclass
class ExperimentSpec:
    experiment_id: str
    method_id: str
    hypothesis: str
    target_module: str
    offline_eval_suite: list[str]
    promotion_metric: str


@dataclass
class MethodRegistryResult:
    run_id: str
    registry_path: str
    experiment_specs_path: str
    report_path: str
    card_count: int
    experiment_count: int
    method_cards: list[MethodCard]
    experiment_specs: list[ExperimentSpec]


class MethodRegistryManager:
    def __init__(
        self,
        *,
        external_brain_dir: Path | None = None,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.external_brain_dir = external_brain_dir or settings.external_brain_dir
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir

    def build_from_opportunities(self, run_id: str, opportunities: list[Any]) -> MethodRegistryResult:
        source_items = [item for item in opportunities if getattr(item, "action", "") != "ignore"]
        method_cards = [self._build_method_card(item) for item in source_items]
        experiment_specs = [
            self._build_experiment_spec(card)
            for item, card in zip(source_items, method_cards, strict=False)
            if getattr(item, "action", "") == "queue_experiment"
        ]

        cards_dir = self.external_brain_dir / "research_library" / "method_cards" / run_id
        cards_dir.mkdir(parents=True, exist_ok=True)
        for card in method_cards:
            (cards_dir / f"{card.method_id}.json").write_text(json.dumps(asdict(card), ensure_ascii=False, indent=2), encoding="utf-8")

        registry_path = self.state_dir / "method_registry.json"
        registry_path.parent.mkdir(parents=True, exist_ok=True)
        registry_path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "run_id": run_id,
                    "items": [asdict(card) for card in method_cards],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        experiment_specs_path = self.state_dir / "experiment_specs.json"
        experiment_specs_path.parent.mkdir(parents=True, exist_ok=True)
        experiment_specs_path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "run_id": run_id,
                    "items": [asdict(spec) for spec in experiment_specs],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        report_path = self.outputs_dir / f"method_registry_{run_id}.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Method Registry Report",
            "",
            f"- Run ID: `{run_id}`",
            f"- Method cards: `{len(method_cards)}`",
            f"- Experiment specs: `{len(experiment_specs)}`",
            "",
        ]
        for card in method_cards:
            lines.extend(
                [
                    f"## {card.name}",
                    "",
                    f"- Method ID: `{card.method_id}`",
                    f"- Category: `{card.category}`",
                    f"- Fit for Jarvis: `{card.fit_for_jarvis}`",
                    f"- Cost profile: `{card.cost_profile}`",
                    f"- Risk profile: `{card.risk_profile}`",
                    "",
                ]
            )
        report_path.write_text("\n".join(lines), encoding="utf-8")

        return MethodRegistryResult(
            run_id=run_id,
            registry_path=str(registry_path),
            experiment_specs_path=str(experiment_specs_path),
            report_path=str(report_path),
            card_count=len(method_cards),
            experiment_count=len(experiment_specs),
            method_cards=method_cards,
            experiment_specs=experiment_specs,
        )

    def _build_method_card(self, opportunity: Any) -> MethodCard:
        title = str(getattr(opportunity, "title", "") or "Untitled signal")
        category = classify_method(" ".join([title, str(getattr(opportunity, "rationale", "")), str(getattr(opportunity, "goal", ""))]))
        method_id = self._slug(title) or str(getattr(opportunity, "opportunity_id", "method"))
        return MethodCard(
            method_id=method_id,
            name=title,
            category=category,
            problem_it_solves=self._problem_statement(opportunity, category),
            mathematical_why=self._math_why(category),
            mechanism=self._mechanism(category),
            requirements=self._requirements(opportunity, category),
            cost_profile=self._cost_profile(opportunity),
            risk_profile=self._risk_profile(opportunity),
            fit_for_jarvis=str(getattr(opportunity, "ceiling_fit", "") or getattr(opportunity, "ceiling_status", "unknown")),
            evidence={
                "source_url": str(getattr(opportunity, "source_url", "")),
                "published": str(getattr(opportunity, "published", "")),
                "trust_score": float(getattr(opportunity, "trust_score", 0.0) or 0.0),
                "novelty_score": float(getattr(opportunity, "novelty_score", 0.0) or 0.0),
                "recommended_action": str(getattr(opportunity, "action", "")),
                "mapped_scenario_id": getattr(opportunity, "mapped_scenario_id", None),
            },
        )

    def _build_experiment_spec(self, method_card: MethodCard) -> ExperimentSpec:
        return ExperimentSpec(
            experiment_id=f"exp-{method_card.method_id}",
            method_id=method_card.method_id,
            hypothesis=f"If JARVIS adopts '{method_card.name}', the targeted path should improve without regressing current behavior.",
            target_module=self._target_module(method_card),
            offline_eval_suite=self._offline_eval_suite(method_card),
            promotion_metric=self._promotion_metric(method_card),
        )

    def _problem_statement(self, opportunity: Any, category: str) -> str:
        title = str(getattr(opportunity, "title", "")).strip()
        goal = str(getattr(opportunity, "goal", "")).strip() or "JARVIS"
        if category.startswith("evaluation_and_safety"):
            return f"Improve how {goal} measures capability, regression, and operational safety using the signal '{title}'."
        if category.startswith("inference_and_serving"):
            return f"Improve latency, context efficiency, or runtime utilization for {goal} using the signal '{title}'."
        if category.startswith("retrieval_and_memory"):
            return f"Improve retrieval grounding and memory retention for {goal} using the signal '{title}'."
        return f"Translate the signal '{title}' into a reusable method that can strengthen {goal}."

    def _math_why(self, category: str) -> str:
        top_level = category.split("/", 1)[0]
        reasons = {
            "math_foundation": "The method matters because it changes the optimization or probabilistic objective the system is implicitly solving.",
            "model_architecture": "The method matters because representational capacity and routing structure change what the model can express per unit compute.",
            "training_and_alignment": "The method matters because better post-training or distillation changes the policy actually executed at inference time.",
            "inference_and_serving": "The method matters because throughput, context reuse, and token scheduling determine effective capability under fixed hardware.",
            "agent_architecture": "The method matters because decomposition and critique change search quality over plans, tools, and actions.",
            "retrieval_and_memory": "The method matters because relevant external context shifts posterior belief and reduces unsupported generation.",
            "evaluation_and_safety": "The method matters because only measured and bounded behavior can be safely promoted into production.",
            "protocols_and_interop": "The method matters because stable protocols reduce coordination overhead and enable tool compatibility.",
        }
        return reasons.get(top_level, "The method matters because it changes the tradeoff between quality, cost, and operational safety.")

    def _mechanism(self, category: str) -> str:
        if category.startswith("agent_architecture"):
            return "Wrap the signal into an explicit planner/critic/judge or memory-routing pattern instead of keeping it as unstructured notes."
        if category.startswith("inference_and_serving"):
            return "Turn the signal into serving policy knobs such as context budgets, cache preference, warmup, or model-role routing."
        if category.startswith("evaluation_and_safety"):
            return "Translate the signal into repeatable evaluation cases and a promotion rule rather than a one-off judgment."
        if category.startswith("retrieval_and_memory"):
            return "Normalize the signal into retrievable artifacts and map it to memory stores with explicit retention rules."
        return "Normalize the signal into a method card, connect it to a target module, and only promote it after offline validation."

    def _requirements(self, opportunity: Any, category: str) -> list[str]:
        requirements = ["Structured method card", "Traceable evidence", "Offline validation"]
        if getattr(opportunity, "mapped_scenario_id", None):
            requirements.append(f"Scenario hint: {getattr(opportunity, 'mapped_scenario_id')}")
        if category.startswith("inference_and_serving"):
            requirements.append("Serving policy update")
        if category.startswith("evaluation_and_safety"):
            requirements.append("Eval registry coverage")
        return requirements

    def _cost_profile(self, opportunity: Any) -> str:
        action = str(getattr(opportunity, "action", "study_only"))
        if action == "defer_capacity":
            return "high"
        if action == "queue_experiment":
            return "medium"
        return "low"

    def _risk_profile(self, opportunity: Any) -> str:
        action = str(getattr(opportunity, "action", "study_only"))
        if action == "queue_experiment":
            return "medium"
        if action == "defer_capacity":
            return "high"
        return "low"

    def _target_module(self, method_card: MethodCard) -> str:
        if method_card.category.startswith("evaluation_and_safety"):
            return "ecosystem/evaluation_layer"
        if method_card.category.startswith("inference_and_serving"):
            return "ecosystem/intelligence/llm_serving"
        if method_card.category.startswith("retrieval_and_memory"):
            return "ecosystem/domains/memory"
        return "ecosystem/runtime"

    def _offline_eval_suite(self, method_card: MethodCard) -> list[str]:
        suite = ["unit_tests", "regression_gate"]
        if method_card.category.startswith("evaluation_and_safety"):
            suite.append("safety_suite")
        if method_card.category.startswith("inference_and_serving"):
            suite.append("cost_latency_suite")
        return suite

    def _promotion_metric(self, method_card: MethodCard) -> str:
        if method_card.category.startswith("inference_and_serving"):
            return "improved_latency_without_regression"
        if method_card.category.startswith("evaluation_and_safety"):
            return "higher_eval_coverage_and_zero_new_regressions"
        return "higher_quality_without_regression"

    def _slug(self, value: str) -> str:
        return SLUG_RE.sub("-", value.lower().strip()).strip("-")[:80]
