import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.evals import DesktopControlFlowRunner


class DesktopControlFlowTests(unittest.TestCase):
    def test_desktop_control_flow_runner_passes_offline_regression_pack(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"desktop_control_flow_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)

            payload = DesktopControlFlowRunner(state_dir=state_dir, outputs_dir=outputs_dir).run()

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["case_count"], 9)
            self.assertEqual(payload["passed_case_count"], 9)
            self.assertTrue(Path(payload["report_path"]).exists())
            self.assertTrue(Path(payload["artifact_root"]).exists())
            self.assertTrue(Path(payload["path"]).exists())
            case_ids = {item["case_id"] for item in payload["cases"]}
            self.assertIn("type_refocus", case_ids)
            self.assertIn("fill_field_reacquire", case_ids)
            self.assertIn("ambiguous_target_block", case_ids)
            self.assertIn("desktop_session_detached_block", case_ids)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_desktop_control_flow_snapshot_reports_unknown_before_first_run(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"desktop_control_flow_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)

            payload = DesktopControlFlowRunner(state_dir=state_dir, outputs_dir=outputs_dir).snapshot()

            self.assertEqual(payload["overall_status"], "unknown")
            self.assertEqual(payload["case_count"], 0)
            self.assertEqual(payload["path"], str(state_dir / "latest_desktop_control_flow.json"))
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
