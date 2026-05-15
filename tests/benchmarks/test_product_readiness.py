import json
import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.readiness import ProductReadinessRunner


class ProductReadinessTests(unittest.TestCase):
    def test_product_readiness_passes_when_all_gates_green(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "pass")
            self.assertTrue(Path(payload["report_path"]).exists())
            self.assertTrue(Path(payload["path"]).exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_product_readiness_blocks_when_lifecycle_fails(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)
            (state_dir / "latest_autonomy_lifecycle.json").write_text(
                json.dumps({"verification_status": "fail"}),
                encoding="utf-8",
            )

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertIn("autonomy_lifecycle", payload["summary"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_product_readiness_blocks_when_prod_soak_proveout_degrades(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)
            (state_dir / "latest_soak_proveout.json").write_text(
                json.dumps({"overall_status": "degraded", "gap_ok": False, "max_gap_hours": 2.0, "max_observed_gap_hours": 76.0}),
                encoding="utf-8",
            )

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertIn("soak_proveout", payload["summary"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_product_readiness_blocks_when_prod_soak_proveout_schema_is_stale(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)
            (state_dir / "latest_soak_proveout.json").write_text(
                json.dumps({"overall_status": "pass"}),
                encoding="utf-8",
            )

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertIn("soak_proveout", payload["summary"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_product_readiness_blocks_when_prod_transcript_degrades(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)
            (state_dir / "latest_transcript_grade.json").write_text(
                json.dumps({"overall_status": "degraded"}),
                encoding="utf-8",
            )

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertIn("transcript_gate", payload["summary"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_product_readiness_blocks_when_office_flow_regression_degrades(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)
            (state_dir / "latest_office_flow_regression.json").write_text(
                json.dumps({"overall_status": "degraded", "summary": "Office flow regression: 6/8 cases passed."}),
                encoding="utf-8",
            )

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertIn("office_flow_regression", payload["summary"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_product_readiness_blocks_when_desktop_control_flow_degrades(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"product_readiness_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            self._write_green_state(state_dir)
            (state_dir / "latest_desktop_control_flow.json").write_text(
                json.dumps({"overall_status": "degraded", "summary": "Desktop control flow regression: 6/8 cases passed."}),
                encoding="utf-8",
            )

            payload = ProductReadinessRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(target_mode="prod")

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertIn("desktop_control_flow", payload["summary"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def _write_green_state(self, state_dir: Path) -> None:
        payloads = {
            "runtime_preflight.json": {"operational_status": "healthy", "overall_status": "healthy"},
            "runtime_watchdog_status.json": {"status": "healthy"},
            "latest_capability_matrix.json": {"overall_status": "pass"},
            "latest_transcript_grade.json": {"overall_status": "pass"},
            "latest_autonomy_outcome_grade.json": {"overall_status": "pass"},
            "latest_soak_run.json": {"overall_status": "pass"},
            "latest_soak_proveout.json": {
                "overall_status": "pass",
                "gap_ok": True,
                "max_gap_hours": 2.0,
                "max_observed_gap_hours": 1.0,
            },
            "latest_autonomy_lifecycle.json": {"verification_status": "pass"},
            "latest_tool_adapter_registry.json": {"overall_status": "pass"},
            "latest_office_flow_regression.json": {"overall_status": "pass", "summary": "Office flow regression: 8/8 cases passed."},
            "latest_desktop_control_flow.json": {"overall_status": "pass", "summary": "Desktop control flow regression: 8/8 cases passed."},
            "latest_promotion_decision.json": {"verdict": "ready", "reason": "All gates green."},
            "latest_canary_state.json": {"status": "idle", "notes": "No active canary."},
        }
        for filename, payload in payloads.items():
            (state_dir / filename).write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
