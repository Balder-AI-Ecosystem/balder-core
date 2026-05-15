import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

from ecosystem.config import get_settings
from ecosystem.evolution import ResearchSelfEvolutionModule


class ResearchSelfEvolutionModuleTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_autonomy_cycle_delegates_to_evolution_manager(self) -> None:
        calls: list[dict] = []

        class _FakeEvolutionManager:
            async def run_cycle(self, goals, *, allow_promotion, step_callback=None):
                calls.append(
                    {
                        "goals": goals,
                        "allow_promotion": allow_promotion,
                        "step_callback": step_callback,
                    }
                )
                return {"status": "ok"}

        module = ResearchSelfEvolutionModule(evolution_manager=_FakeEvolutionManager())

        result = await module.run_autonomy_cycle(["AI"], allow_promotion=False, step_callback="callback")

        self.assertEqual(result["status"], "ok")
        self.assertEqual(
            calls,
            [{"goals": ["AI"], "allow_promotion": False, "step_callback": "callback"}],
        )

    async def test_runtime_snapshot_reads_state_artifacts(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"research_self_evolution_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        external_brain_dir = root / "external"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            external_brain_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "autonomy_state.json").write_text(
                json.dumps({"updated_at": "2026-04-12T00:00:00Z", "final_mode": "research"}),
                encoding="utf-8",
            )
            (state_dir / "method_registry.json").write_text(
                json.dumps({"items": [{"method_id": "m1"}, {"method_id": "m2"}]}),
                encoding="utf-8",
            )
            (state_dir / "experiment_specs.json").write_text(
                json.dumps({"items": [{"experiment_id": "e1"}]}),
                encoding="utf-8",
            )
            (state_dir / "source_health.json").write_text(
                json.dumps({"items": [{"source_id": "arxiv"}]}),
                encoding="utf-8",
            )
            (state_dir / "upgrade_candidates.json").write_text(
                json.dumps({"items": [{"candidate_id": "scenario:test"}]}),
                encoding="utf-8",
            )
            (state_dir / "failure_registry.json").write_text(
                json.dumps({"items": [{"failure_id": "failure-1"}]}),
                encoding="utf-8",
            )
            module = ResearchSelfEvolutionModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                external_brain_dir=external_brain_dir,
                evolution_manager=SimpleNamespace(),
            )
            module.ready_scenarios = lambda: ["readable_model_error_message"]  # type: ignore[method-assign]

            snapshot = module.runtime_snapshot()

            self.assertEqual(snapshot["status"], "research")
            self.assertEqual(snapshot["counters"]["method_card_count"], 2)
            self.assertEqual(snapshot["counters"]["experiment_spec_count"], 1)
            self.assertEqual(snapshot["counters"]["ready_scenario_count"], 1)
            self.assertEqual(snapshot["counters"]["seaf_role_count"], 7)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    async def test_module_manifest_is_valid(self) -> None:
        manifest = ResearchSelfEvolutionModule(evolution_manager=SimpleNamespace()).module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "research_self_evolution")


if __name__ == "__main__":
    unittest.main()
