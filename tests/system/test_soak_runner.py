import json
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from ecosystem.evaluation_layer.benchmarks import SoakRunner


class SoakRunnerTests(unittest.TestCase):
    def test_soak_runner_records_probe_results(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"soak_runner_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "runtime_watchdog_status.json").write_text(
                json.dumps({"status": "healthy", "message": "ok"}),
                encoding="utf-8",
            )
            (state_dir / "latest_capability_matrix.json").write_text(
                json.dumps({"overall_status": "pass", "passed_suites": 7, "total_suites": 7}),
                encoding="utf-8",
            )
            runner = SoakRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            runner.preflight_manager = SimpleNamespace(run=lambda: {"overall_status": "healthy"})

            with (
                patch.object(runner, "_service_mode_available", return_value=False),
                patch.object(
                    runner,
                    "_run_probe_message",
                    side_effect=[
                        {"content": "Xin chao.", "model": "gemma", "mode": "chat", "intent": "greeting"},
                        {"content": "Toi la JARVIS.", "model": "gemma", "mode": "chat", "intent": "identity_query"},
                    ],
                ),
                patch.object(runner, "_runtime_preflight", return_value={"overall_status": "healthy"}),
                patch.object(runner, "_runtime_watchdog", return_value={"status": "healthy", "message": "ok"}),
                patch.object(runner, "_server_available", return_value=True),
                patch.object(runner, "_sleep", return_value=None),
                patch(
                    "ecosystem.evaluation_layer.benchmarks.soak_runner.TranscriptGradeRunner.run",
                    return_value={"overall_status": "pass"},
                ) as transcript_run,
            ):
                result = runner.run(probe_count=2, interval_seconds=0.0)

            self.assertEqual(result["overall_status"], "pass")
            self.assertEqual(result["passed_probes"], 2)
            self.assertEqual(result["total_probes"], 2)
            transcript_run.assert_called_once_with(max_traces=8)
            self.assertTrue((state_dir / "latest_soak_run.json").exists())
            self.assertTrue(Path(result["report_path"]).exists())
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_soak_runner_does_not_double_transcript_window_for_recovery_soaks(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"soak_runner_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "latest_capability_matrix.json").write_text(
                json.dumps({"overall_status": "pass", "passed_suites": 7, "total_suites": 7}),
                encoding="utf-8",
            )
            runner = SoakRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            with (
                patch.object(runner, "_service_mode_available", return_value=False),
                patch.object(
                    runner,
                    "_run_probe_message",
                    return_value={"content": "Xin chao.", "model": "gemma", "mode": "chat", "intent": "greeting"},
                ),
                patch.object(runner, "_runtime_preflight", return_value={"overall_status": "healthy"}),
                patch.object(runner, "_runtime_watchdog", return_value={"status": "healthy", "message": "ok"}),
                patch.object(runner, "_latest_chat_trace", return_value={}),
                patch.object(runner, "_server_available", return_value=True),
                patch.object(runner, "_sleep", return_value=None),
                patch(
                    "ecosystem.evaluation_layer.benchmarks.soak_runner.TranscriptGradeRunner.run",
                    return_value={"overall_status": "pass"},
                ) as transcript_run,
            ):
                result = runner.run(probe_count=8, interval_seconds=0.0)

            self.assertEqual(result["overall_status"], "pass")
            transcript_run.assert_called_once_with(max_traces=8)
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_soak_runner_marks_blocked_when_preflight_blocked(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"soak_runner_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "runtime_watchdog_status.json").write_text(
                json.dumps({"status": "blocked", "message": "blocked"}),
                encoding="utf-8",
            )
            runner = SoakRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            runner.preflight_manager = SimpleNamespace(run=lambda: {"overall_status": "blocked"})

            with (
                patch.object(runner, "_service_mode_available", return_value=False),
                patch.object(runner, "_run_probe_message", return_value={"content": "", "model": "gemma", "mode": "chat", "intent": "greeting"}),
                patch.object(runner, "_runtime_preflight", return_value={"overall_status": "blocked"}),
                patch.object(runner, "_runtime_watchdog", return_value={"status": "blocked", "message": "blocked"}),
                patch.object(runner, "_server_available", return_value=False),
                patch.object(runner, "_sleep", return_value=None),
                patch("ecosystem.evaluation_layer.benchmarks.soak_runner.TranscriptGradeRunner.run", return_value={"overall_status": "unknown"}),
            ):
                result = runner.run(probe_count=1, interval_seconds=0.0)

            self.assertEqual(result["overall_status"], "blocked")
            self.assertEqual(result["passed_probes"], 0)
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_soak_runner_prefers_service_context_when_available(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"soak_runner_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "latest_capability_matrix.json").write_text(
                json.dumps({"overall_status": "pass", "passed_suites": 7, "total_suites": 7}),
                encoding="utf-8",
            )
            runner = SoakRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            with (
                patch.object(runner, "_service_mode_available", return_value=True),
                patch.object(runner, "_run_probe_via_service", return_value={"content": "Xin chao.", "model": "gemma", "mode": "chat", "intent": "greeting"}),
                patch.object(runner, "_runtime_preflight", return_value={"overall_status": "healthy"}),
                patch.object(runner, "_runtime_watchdog", return_value={"status": "healthy", "message": "ok"}),
                patch.object(runner, "_latest_chat_trace", return_value={}),
                patch.object(runner, "_server_available", return_value=True),
                patch("ecosystem.evaluation_layer.benchmarks.soak_runner.TranscriptGradeRunner.run", return_value={"overall_status": "pass"}),
            ):
                result = runner.run(probe_count=1, interval_seconds=0.0)

            self.assertEqual(result["overall_status"], "pass")
            self.assertEqual(result["items"][0]["preflight_status"], "healthy")
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_soak_runner_ignores_watchdog_degraded_when_only_proveout_is_pending(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"soak_runner_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "latest_capability_matrix.json").write_text(
                json.dumps({"overall_status": "pass", "passed_suites": 7, "total_suites": 7}),
                encoding="utf-8",
            )
            runner = SoakRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            watchdog_payload = {
                "status": "degraded",
                "message": "Soak prove-out is degraded: pending coverage.",
                "preflight_status": "healthy",
                "queue_saturation": False,
                "stale_source_count": 0,
                "soak_proveout_status": "degraded",
                "daily_overdue": False,
                "weekly_overdue": False,
                "recovery_action": None,
            }

            with (
                patch.object(runner, "_service_mode_available", return_value=False),
                patch.object(
                    runner,
                    "_run_probe_message",
                    return_value={"content": "Xin chao.", "model": "gemma", "mode": "chat", "intent": "greeting"},
                ),
                patch.object(runner, "_runtime_preflight", return_value={"overall_status": "healthy"}),
                patch.object(runner, "_runtime_watchdog", return_value=watchdog_payload),
                patch.object(runner, "_latest_chat_trace", return_value={}),
                patch.object(runner, "_server_available", return_value=True),
                patch("ecosystem.evaluation_layer.benchmarks.soak_runner.TranscriptGradeRunner.run", return_value={"overall_status": "pass"}),
            ):
                result = runner.run(probe_count=1, interval_seconds=0.0)

            self.assertEqual(result["overall_status"], "pass")
            self.assertEqual(result["items"][0]["watchdog_status"], "degraded")
            self.assertEqual(result["items"][0]["verdict"], "pass")
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_soak_runner_ignores_watchdog_degraded_when_only_sources_are_stale(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"soak_runner_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "latest_capability_matrix.json").write_text(
                json.dumps({"overall_status": "pass", "passed_suites": 7, "total_suites": 7}),
                encoding="utf-8",
            )
            runner = SoakRunner(state_dir=state_dir, outputs_dir=outputs_dir)

            watchdog_payload = {
                "status": "degraded",
                "message": "10 knowledge source(s) are stale.",
                "preflight_status": "healthy",
                "queue_saturation": False,
                "stale_source_count": 10,
                "soak_proveout_status": "blocked",
                "daily_overdue": False,
                "weekly_overdue": False,
                "recovery_action": None,
            }

            with (
                patch.object(runner, "_service_mode_available", return_value=False),
                patch.object(
                    runner,
                    "_run_probe_message",
                    return_value={"content": "Xin chao.", "model": "gemma", "mode": "chat", "intent": "greeting"},
                ),
                patch.object(runner, "_runtime_preflight", return_value={"overall_status": "healthy"}),
                patch.object(runner, "_runtime_watchdog", return_value=watchdog_payload),
                patch.object(runner, "_latest_chat_trace", return_value={}),
                patch.object(runner, "_server_available", return_value=True),
                patch("ecosystem.evaluation_layer.benchmarks.soak_runner.TranscriptGradeRunner.run", return_value={"overall_status": "pass"}),
            ):
                result = runner.run(probe_count=1, interval_seconds=0.0)

            self.assertEqual(result["overall_status"], "pass")
            self.assertEqual(result["items"][0]["watchdog_status"], "degraded")
            self.assertEqual(result["items"][0]["verdict"], "pass")
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
