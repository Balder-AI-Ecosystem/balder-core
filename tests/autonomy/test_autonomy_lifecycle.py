import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_control import AutonomyRunController
from ecosystem.runtime.autonomy_lifecycle import (
    build_autonomy_lifecycle_record,
    classify_failure,
    read_latest_lifecycle_status,
    write_autonomy_lifecycle_record,
)


class AutonomyLifecycleTests(unittest.TestCase):
    def test_classifies_preflight_block_and_timeout(self) -> None:
        self.assertEqual(classify_failure(status="blocked", preflight_status="blocked"), "preflight_blocked")
        self.assertEqual(
            classify_failure(status="interrupted", recovery_action="heartbeat_timeout"),
            "timeout",
        )

    def test_lifecycle_record_verifies_required_artifacts(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"autonomy_lifecycle_{uuid.uuid4().hex}"
        try:
            root.mkdir(parents=True, exist_ok=True)
            state_path = root / "autonomy_state.json"
            pulse_path = root / "research_pulse.md"
            state_path.write_text("{}", encoding="utf-8")
            pulse_path.write_text("# Pulse\n", encoding="utf-8")

            record = build_autonomy_lifecycle_record(
                {
                    "status": "completed",
                    "run_id": "run-1",
                    "final_mode": "research",
                    "autonomy_state_path": str(state_path),
                    "research_pulse_report_path": str(pulse_path),
                }
            )

            self.assertEqual(record.verification_status, "pass")
            self.assertIsNone(record.failure_category)
            self.assertIn("self_upgrade_report_path", {check.name for check in record.checks})
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_write_and_read_latest_lifecycle_status(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_lifecycle_state_{uuid.uuid4().hex}"
        try:
            record = build_autonomy_lifecycle_record({"status": "failed", "run_id": "run-2", "error": "boom"})

            path = write_autonomy_lifecycle_record(record, state_dir=state_dir)

            self.assertTrue(Path(path).exists())
            self.assertEqual(read_latest_lifecycle_status(state_dir), "fail")
            self.assertTrue((state_dir / "autonomy_lifecycle_history.jsonl").exists())
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


class AutonomyControllerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_controller_writes_lifecycle_record_for_completed_run(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_lifecycle_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        autonomy_state = state_dir / "autonomy_state.json"
        pulse_report = state_dir / "research_pulse.md"
        autonomy_state.write_text("{}", encoding="utf-8")
        pulse_report.write_text("# Pulse\n", encoding="utf-8")
        controller = AutonomyRunController(state_dir=state_dir)
        preflight_path = str(state_dir / "runtime_preflight.json")
        fake_result = SimpleNamespace(
            final_mode="research",
            autonomy_state_path=str(autonomy_state),
            self_upgrade_report_path=None,
            research_pulse_report_path=str(pulse_report),
        )

        with patch.object(
            controller.preflight,
            "run",
            return_value={"overall_status": "healthy", "path": preflight_path},
        ):
            with patch(
                "ecosystem.runtime.autonomy_control.AutonomousEvolutionManager.run_cycle",
                new=AsyncMock(return_value=fake_result),
            ):
                await controller.trigger(goals=["AI"], allow_promotion=False, trigger_source="manual")
                await controller._task

        latest = controller.snapshot()
        self.assertEqual(latest["status"], "completed")
        self.assertEqual(latest["verification_status"], "pass")
        self.assertTrue(Path(latest["lifecycle_record_path"]).exists())
        lifecycle = json.loads(Path(latest["lifecycle_record_path"]).read_text(encoding="utf-8"))
        self.assertEqual(lifecycle["run_id"], latest["run_id"])
        self.assertEqual(lifecycle["verification_status"], "pass")


if __name__ == "__main__":
    unittest.main()
