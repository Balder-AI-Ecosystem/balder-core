import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.regression import DesktopControlFlowRunner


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
            self.assertEqual(payload["case_count"], 22)
            self.assertEqual(payload["passed_case_count"], 22)
            self.assertTrue(Path(payload["report_path"]).exists())
            self.assertTrue(Path(payload["artifact_root"]).exists())
            self.assertTrue(Path(payload["path"]).exists())
            case_ids = {item["case_id"] for item in payload["cases"]}
            self.assertIn("type_refocus", case_ids)
            self.assertIn("fill_field_reacquire", case_ids)
            self.assertIn("click_text_verify_recovery", case_ids)
            self.assertIn("fill_field_verify_recovery", case_ids)
            self.assertIn("ambiguous_target_block", case_ids)
            self.assertIn("desktop_session_detached_block", case_ids)
            self.assertIn("registration_fill_form_preview", case_ids)
            self.assertIn("registration_fill_required_fields", case_ids)
            self.assertIn("registration_missing_required_field_block", case_ids)
            self.assertIn("registration_ambiguous_field_block", case_ids)
            self.assertIn("registration_submit_identity_mismatch_block", case_ids)
            self.assertIn("registration_dropdown_select_country", case_ids)
            self.assertIn("registration_terms_checkbox_policy_block", case_ids)
            self.assertIn("registration_captcha_block", case_ids)
            self.assertIn("registration_cookie_banner_recovery", case_ids)
            self.assertIn("registration_post_submit_success_detection", case_ids)
            self.assertIn("registration_post_submit_validation_error", case_ids)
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
