import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.regression import OfficeFlowRegressionRunner


class OfficeFlowRegressionRunnerTests(unittest.TestCase):
    def test_runner_persists_green_regression_pack(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"office_flow_regression_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)

            payload = OfficeFlowRegressionRunner(state_dir=state_dir, outputs_dir=outputs_dir).run()

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["case_count"], 14)
            self.assertEqual(payload["passed_case_count"], 14)
            self.assertTrue(Path(payload["report_path"]).exists())
            self.assertTrue(Path(payload["path"]).exists())
            self.assertTrue(Path(payload["artifact_root"]).exists())
            case_ids = {item["case_id"] for item in payload["cases"]}
            self.assertIn("draft_reply", case_ids)
            self.assertIn("create_calendar_event_confirm", case_ids)
            self.assertIn("create_reminder_confirm", case_ids)
            self.assertIn("meeting_notes_summary", case_ids)
            self.assertIn("compose_document", case_ids)
            self.assertIn("context_evidence_propagation", case_ids)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_snapshot_returns_unknown_before_first_run(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"office_flow_regression_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)

            payload = OfficeFlowRegressionRunner(state_dir=state_dir, outputs_dir=outputs_dir).snapshot()

            self.assertEqual(payload["overall_status"], "unknown")
            self.assertEqual(payload["case_count"], 0)
            self.assertEqual(payload["path"], str(state_dir / "latest_office_flow_regression.json"))
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
