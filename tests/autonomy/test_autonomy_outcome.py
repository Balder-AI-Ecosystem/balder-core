import json
import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.regression import AutonomyOutcomeGradeRunner


class AutonomyOutcomeGradeTests(unittest.TestCase):
    def test_runner_passes_completed_research_run(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"autonomy_outcome_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            history_path = state_dir / "autonomy_run_history.jsonl"
            history_path.write_text(
                json.dumps(
                    {
                        "run_id": "run-1",
                        "status": "completed",
                        "final_mode": "research",
                        "trigger_source": "manual",
                        "started_at": "2026-04-06T05:00:00+00:00",
                        "finished_at": "2026-04-06T05:01:00+00:00",
                        "preflight_status": "healthy",
                        "autonomy_state_path": "runtime/state/autonomy_state.json",
                        "research_pulse_report_path": "runtime/outputs/research_pulse.md",
                        "error": None,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            runner = AutonomyOutcomeGradeRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            payload = runner.run(max_runs=3)

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["passed_runs"], 1)
            self.assertTrue(Path(payload["report_path"]).exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_runner_degrades_when_latest_runs_fail(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"autonomy_outcome_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            history_path = state_dir / "autonomy_run_history.jsonl"
            history_lines = [
                {
                    "run_id": "run-2",
                    "status": "failed",
                    "final_mode": None,
                    "trigger_source": "manual",
                    "started_at": "2026-04-06T05:10:00+00:00",
                    "finished_at": "2026-04-06T05:11:00+00:00",
                    "preflight_status": "healthy",
                    "autonomy_state_path": None,
                    "research_pulse_report_path": None,
                    "error": "boom",
                    "message": "Autonomy cycle run-2 failed.",
                },
                {
                    "run_id": "run-1",
                    "status": "completed",
                    "final_mode": "research",
                    "trigger_source": "manual",
                    "started_at": "2026-04-06T05:00:00+00:00",
                    "finished_at": "2026-04-06T05:01:00+00:00",
                    "preflight_status": "healthy",
                    "autonomy_state_path": "runtime/state/autonomy_state.json",
                    "research_pulse_report_path": "runtime/outputs/research_pulse.md",
                    "error": None,
                },
            ]
            history_path.write_text(
                "\n".join(json.dumps(item) for item in history_lines) + "\n",
                encoding="utf-8",
            )
            runner = AutonomyOutcomeGradeRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            payload = runner.run(max_runs=3)

            self.assertEqual(payload["overall_status"], "degraded")
            self.assertEqual(payload["passed_runs"], 1)
            self.assertEqual(payload["total_runs"], 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
