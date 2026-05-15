import json
import shutil
import unittest
import uuid
from types import SimpleNamespace

from ecosystem.config import get_settings
from ecosystem.governance_layer.tool_registry import ControlPlaneModule


class ControlPlaneModuleTests(unittest.TestCase):
    def test_runtime_snapshot_aggregates_control_plane_surfaces(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"control_plane_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "model_role_registry.json").write_text(
                json.dumps({"items": [{"role_id": "reasoning"}, {"role_id": "coder"}]}),
                encoding="utf-8",
            )
            (state_dir / "context_budgets.json").write_text(
                json.dumps({"items": [{"role": "reasoning"}]}),
                encoding="utf-8",
            )
            (state_dir / "self_model_inventory.json").write_text(
                json.dumps({"module_count": 5, "route_count": 11}),
                encoding="utf-8",
            )
            fake_gate = SimpleNamespace(
                snapshot_canary=lambda: {
                    "updated_at": "2026-04-12T00:00:00Z",
                    "status": "active",
                    "candidate_id": "scenario:test",
                    "rollback_tier": "repo_snapshot",
                }
            )
            module = ControlPlaneModule(state_dir=state_dir, outputs_dir=outputs_dir, promotion_gate=fake_gate)

            snapshot = module.runtime_snapshot()

            self.assertEqual(snapshot["status"], "available")
            self.assertEqual(snapshot["counters"]["model_role_count"], 2)
            self.assertEqual(snapshot["counters"]["self_model_module_count"], 5)
            self.assertEqual(snapshot["governance"]["canary"]["status"], "active")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_module_manifest_is_valid(self) -> None:
        module = ControlPlaneModule(
            promotion_gate=SimpleNamespace(snapshot_canary=lambda: {"status": "idle"})
        )

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "control_plane")

    def test_governance_snapshot_includes_latest_decision_when_present(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"control_plane_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "latest_promotion_decision.json").write_text(
                json.dumps({"decision_id": "decision-1", "verdict": "canary"}),
                encoding="utf-8",
            )
            module = ControlPlaneModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                promotion_gate=SimpleNamespace(snapshot_canary=lambda: {"status": "idle"}),
            )

            snapshot = module.governance_snapshot()

            self.assertEqual(snapshot["latest_decision"]["decision_id"], "decision-1")
            self.assertEqual(snapshot["canary"]["status"], "idle")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
