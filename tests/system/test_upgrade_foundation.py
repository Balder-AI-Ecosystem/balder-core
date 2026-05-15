import json
import unittest
import uuid
from types import SimpleNamespace

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.regression import EvalRegistry, EvalRunner
from ecosystem.governance_layer.policies import PromotionGate
from ecosystem.domains.hardware import HardwareProfiler
from ecosystem.research.method_registry import MethodRegistryManager
from ecosystem.research.pulse import ResearchOpportunity
from ecosystem.runtime.context_budget import ContextBudgetManager
from ecosystem.self_upgrade.self_audit import SelfAuditManager
from ecosystem.intelligence.llm_serving import ServingPolicyBuilder


class UpgradeFoundationTests(unittest.TestCase):
    def _temp_root(self, prefix: str):
        settings = get_settings()
        root = settings.tmp_dir / f"{prefix}_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        (root / "state").mkdir(parents=True, exist_ok=True)
        (root / "outputs").mkdir(parents=True, exist_ok=True)
        (root / "external").mkdir(parents=True, exist_ok=True)
        return root

    def test_method_registry_builds_cards_and_experiments(self) -> None:
        root = self._temp_root("method_registry")
        manager = MethodRegistryManager(
            external_brain_dir=root / "external",
            state_dir=root / "state",
            outputs_dir=root / "outputs",
        )
        opportunity = ResearchOpportunity(
            opportunity_id="sig-1",
            title="Prompt portability for agent systems",
            source_url="https://example.invalid/prompt-portability",
            published="2026-04-05T00:00:00Z",
            source_type="paper",
            trust_score=0.8,
            novelty_score=0.9,
            impact_score=0.7,
            relevance_score=0.8,
            category="system_optimization",
            ceiling_status="fits_current_ceiling",
            ceiling_fit="fits_current_ceiling",
            action="queue_experiment",
            rationale="Maps well to a safe prompt portability scenario.",
            mapped_scenario_id="readable_language_hint_prompt",
            goal="AI",
            dedup_key="sig-1",
        )
        result = manager.build_from_opportunities("run-1", [opportunity])
        self.assertEqual(result.card_count, 1)
        self.assertEqual(result.experiment_count, 1)
        self.assertTrue((root / "state" / "method_registry.json").exists())

    def test_self_audit_writes_snapshot_and_candidates(self) -> None:
        root = self._temp_root("self_audit")
        manager = SelfAuditManager(root_dir=get_settings().root_dir, state_dir=root / "state")
        result = manager.run(
            ready_scenarios=["readable_model_error_message"],
            deferred_upgrades=[],
            research_queue_items=[{"opportunity_id": "sig-1", "title": "Signal", "action": "queue_experiment", "rationale": "Test"}],
        )
        self.assertTrue(result.snapshot.runtime_components)
        self.assertGreaterEqual(len(result.upgrade_candidates), 2)
        self.assertTrue(result.snapshot_path.endswith("system_snapshot.json"))
        self.assertTrue(result.self_model_inventory_path.endswith("self_model_inventory.json"))
        self.assertTrue(result.self_model_route_index_path.endswith("self_model_routes.json"))
        self.assertTrue(result.self_model_state_schema_path.endswith("self_model_state_schema.json"))
        self.assertTrue(result.self_model_manifest_path.endswith("self_model_manifest.json"))
        self.assertGreater(result.self_model_module_count, 0)
        self.assertGreater(result.self_model_route_count, 0)

    def test_eval_and_promotion_gate_stay_consistent(self) -> None:
        root = self._temp_root("upgrade_foundation")
        eval_registry_path = EvalRegistry(state_dir=root / "state").write_default()
        self.assertTrue(eval_registry_path.endswith("eval_registry.json"))
        (root / "state" / "latest_capability_matrix.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (root / "state" / "latest_transcript_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (root / "state" / "latest_soak_run.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (root / "state" / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )

        command = SimpleNamespace(passed=True, duration_seconds=1.5)
        baseline = SimpleNamespace(commands=[SimpleNamespace(passed=False, duration_seconds=1.5)], passed=False)
        workspace = SimpleNamespace(commands=[command], passed=True)
        review = SimpleNamespace(approved=True)
        promotion = SimpleNamespace(success=True, rollback_triggered=False)
        eval_run, eval_path = EvalRunner(state_dir=root / "state", outputs_dir=root / "outputs").evaluate_self_upgrade(
            run_id="run-1",
            candidate_id="scenario:readable_model_error_message",
            review=review,
            baseline=baseline,
            candidate=workspace,
            promotion=promotion,
        )
        decision, decision_path = PromotionGate(state_dir=root / "state", outputs_dir=root / "outputs").decide(
            run_id="run-1",
            candidate_id=eval_run.candidate_id,
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )
        self.assertEqual(decision.verdict, "canary")
        self.assertTrue(decision.canary_required)
        self.assertTrue(str(decision.canary_state_path or "").endswith("latest_canary_state.json"))
        self.assertTrue(eval_path.endswith("latest_eval_run.json"))
        self.assertTrue(decision_path.endswith("latest_promotion_decision.json"))

    def test_runtime_compute_foundation_writes_profiles(self) -> None:
        root = self._temp_root("runtime_compute")
        hardware_profile, hardware_path = HardwareProfiler(state_dir=root / "state").assess(server_available=False, sandbox_mode="subprocess")
        registry, registry_path, serving_policy, serving_path = ServingPolicyBuilder(state_dir=root / "state").build(hardware_profile)
        context_budgets, context_path = ContextBudgetManager(state_dir=root / "state").build()

        self.assertTrue(hardware_path.endswith("compute_profile.json"))
        self.assertTrue(registry_path.endswith("model_role_registry.json"))
        self.assertTrue(serving_path.endswith("serving_policy.json"))
        self.assertTrue(context_path.endswith("context_budgets.json"))
        self.assertGreaterEqual(len(registry), 4)
        self.assertGreaterEqual(len(context_budgets), 5)
        self.assertGreaterEqual(serving_policy.max_parallel_jobs, 1)


if __name__ == "__main__":
    unittest.main()
