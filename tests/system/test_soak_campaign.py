import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.regression import SoakCampaignRunner


class SoakCampaignTests(unittest.TestCase):
    def test_campaign_records_pass_when_all_rounds_pass(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"soak_campaign_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            runner = SoakCampaignRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            with patch.object(
                runner.soak_runner,
                "run",
                side_effect=[
                    {"overall_status": "pass", "passed_probes": 2, "total_probes": 2, "pass_rate": 1.0, "report_path": "r1.md"},
                    {"overall_status": "pass", "passed_probes": 2, "total_probes": 2, "pass_rate": 1.0, "report_path": "r2.md"},
                ],
            ):
                payload = runner.run(rounds=2, interval_minutes=0, probe_count=2, sleep_between_rounds=False)

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["passed_rounds"], 2)
            self.assertTrue(Path(payload["report_path"]).exists())
            history_path = state_dir / "soak_campaign_history.jsonl"
            self.assertTrue(history_path.exists())
            history_lines = [line for line in history_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(history_lines), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_campaign_degrades_when_any_round_degrades(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"soak_campaign_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            runner = SoakCampaignRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            with patch.object(
                runner.soak_runner,
                "run",
                side_effect=[
                    {"overall_status": "pass", "passed_probes": 2, "total_probes": 2, "pass_rate": 1.0, "report_path": "r1.md"},
                    {"overall_status": "degraded", "passed_probes": 1, "total_probes": 2, "pass_rate": 0.5, "report_path": "r2.md"},
                ],
            ):
                payload = runner.run(rounds=2, interval_minutes=0, probe_count=2, sleep_between_rounds=False)

            self.assertEqual(payload["overall_status"], "degraded")
            self.assertEqual(payload["passed_rounds"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
