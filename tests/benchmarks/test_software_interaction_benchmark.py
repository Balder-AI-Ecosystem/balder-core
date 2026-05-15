import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.benchmarks import SoftwareInteractionBenchmarkRunner


class SoftwareInteractionBenchmarkTests(unittest.TestCase):
    def test_benchmark_passes_with_stubbed_cases(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_benchmark_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            runner = SoftwareInteractionBenchmarkRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(
                runner,
                "_run_browser_cases",
                return_value=[
                    runner._case("browser_requires_confirmation", True, "status=awaiting_confirmation"),
                    runner._case("browser_fetch_local_fixture", True, "status=completed"),
                    runner._case("browser_dry_run_preview", True, "status=preview"),
                ],
            ), patch.object(
                runner,
                "_run_browser_session_cases",
                return_value=[
                    runner._case("browser_session_observe_extension", True, "status=completed"),
                    runner._case("browser_session_click_text_extension_reconnect_recovery", True, "status=completed"),
                    runner._case("browser_session_click_text_extension_session_handoff", True, "status=completed"),
                    runner._case("browser_session_click_text_extension", True, "status=completed"),
                    runner._case("browser_session_fill_field_extension", True, "status=completed"),
                ],
            ), patch.object(
                runner,
                "_run_gui_cases",
                return_value=[
                    runner._case("gui_capture_preview", True, "status=preview"),
                    runner._case("gui_launch_requires_confirmation", True, "status=awaiting_confirmation"),
                    runner._case("gui_launch_fixture", True, "status=completed"),
                    runner._case("gui_window_discovery", True, "status=completed"),
                    runner._case("gui_send_keys_updates_fixture_state", True, "status=completed"),
                    runner._case("gui_capture_screen_executes", True, "status=completed"),
                    runner._case("gui_terminate_fixture", True, "status=completed"),
                ],
            ):
                payload = runner.run()

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["passed_cases"], payload["total_cases"])
            self.assertTrue(Path(payload["report_path"]).exists())
            self.assertTrue((state_dir / "latest_software_interaction_benchmark.json").exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_cases_complete_extension_round_trip(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_benchmark_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            runner = SoftwareInteractionBenchmarkRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            fixture_path = runner._write_browser_fixture()

            items = runner._run_browser_session_cases(fixture_path)

            statuses = {item.case_id: item.status for item in items}
            self.assertEqual(statuses["browser_session_observe_extension"], "pass")
            self.assertEqual(statuses["browser_session_click_text_extension_reconnect_recovery"], "pass")
            self.assertEqual(statuses["browser_session_click_text_extension_session_handoff"], "pass")
            self.assertEqual(statuses["browser_session_click_text_extension"], "pass")
            self.assertEqual(statuses["browser_session_fill_field_extension"], "pass")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
