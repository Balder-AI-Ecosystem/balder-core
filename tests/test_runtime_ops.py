import json
import shutil
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_control import AutonomyRunController, ZoneInfoNotFoundError
from ecosystem.runtime.ops_reporter import RuntimeOpsReporter
from ecosystem.runtime.preflight import RuntimePreflightCheck, RuntimePreflightManager


class RuntimePreflightTests(unittest.TestCase):
    @patch("ecosystem.runtime.preflight.RuntimePreflightManager._check_runtime_paths")
    @patch("ecosystem.runtime.preflight.LabRuntimeInspector.inspect")
    @patch("ecosystem.runtime.preflight.LLMClient.server_available", return_value=True)
    def test_preflight_writes_healthy_report(self, _server_available, mock_inspect, mock_paths) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_preflight_{uuid.uuid4().hex}"
        mock_paths.return_value = RuntimePreflightCheck(
            name="runtime_paths",
            status="healthy",
            detail="Runtime directories are present and writable.",
        )
        mock_inspect.return_value = (
            SimpleNamespace(docker_image="jarvis-lab:latest", writable_lab_ready=True, reason="docker_ready"),
            str(state_dir / "lab_runtime.json"),
        )
        manager = RuntimePreflightManager(state_dir=state_dir)

        report = manager.run()

        self.assertEqual(report["overall_status"], "healthy")
        self.assertTrue(Path(report["path"]).exists())

    @patch("ecosystem.runtime.preflight.LabRuntimeInspector.inspect")
    @patch("ecosystem.runtime.preflight.LLMClient.server_available", return_value=False)
    def test_preflight_blocks_when_model_runtime_is_down(self, _server_available, mock_inspect) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_preflight_{uuid.uuid4().hex}"
        mock_inspect.return_value = (
            SimpleNamespace(docker_image="jarvis-lab:latest", writable_lab_ready=True, reason="docker_ready"),
            str(state_dir / "lab_runtime.json"),
        )
        manager = RuntimePreflightManager(state_dir=state_dir)

        report = manager.run()

        self.assertEqual(report["overall_status"], "blocked")
        self.assertEqual(
            next(item["status"] for item in report["checks"] if item["name"] == "model_runtime"),
            "blocked",
        )

    @patch("ecosystem.runtime.preflight.LabRuntimeInspector.inspect")
    @patch("ecosystem.runtime.preflight.LLMClient.server_available", return_value=True)
    def test_preflight_degrades_when_docker_lab_is_unavailable_but_core_runtime_is_healthy(
        self,
        _server_available,
        mock_inspect,
    ) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_preflight_{uuid.uuid4().hex}"
        mock_inspect.return_value = (
            SimpleNamespace(
                docker_image="jarvis-lab:latest",
                writable_lab_ready=False,
                reason="docker access denied",
            ),
            str(state_dir / "lab_runtime.json"),
        )
        manager = RuntimePreflightManager(state_dir=state_dir)

        report = manager.run()

        self.assertEqual(report["overall_status"], "degraded")
        self.assertEqual(report["operational_status"], "healthy")
        self.assertTrue(report["chat_runtime_ready"])
        self.assertTrue(report["research_runtime_ready"])
        self.assertFalse(report["self_upgrade_lab_ready"])
        self.assertEqual(
            next(item["status"] for item in report["checks"] if item["name"] == "lab_runtime"),
            "blocked",
        )

    def test_preflight_runtime_paths_uses_unique_probe_and_ignores_legacy_probe(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"runtime_preflight_paths_{uuid.uuid4().hex}"
        runtime_dir = root / "runtime"
        try:
            settings = SimpleNamespace(
                logs_dir=runtime_dir / "logs",
                outputs_dir=runtime_dir / "outputs",
                state_dir=runtime_dir / "state",
                tmp_dir=runtime_dir / "tmp",
            )
            settings.tmp_dir.mkdir(parents=True, exist_ok=True)
            legacy_probe = settings.tmp_dir / ".runtime_preflight_probe"
            legacy_probe.write_text("ok", encoding="utf-8")

            manager = RuntimePreflightManager(state_dir=settings.state_dir)
            manager.settings = settings

            result = manager._check_runtime_paths()

            self.assertEqual(result.status, "healthy")
            self.assertTrue((settings.logs_dir / "runtime_preflight_logs.probe").exists())
            self.assertEqual(legacy_probe.read_text(encoding="utf-8"), "ok")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class AutonomyControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_controller_blocks_run_when_preflight_is_blocked(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        controller = AutonomyRunController(state_dir=state_dir)
        preflight_path = str(state_dir / "runtime_preflight.json")

        with patch.object(
            controller.preflight,
            "run",
            return_value={"overall_status": "blocked", "path": preflight_path},
        ):
            snapshot = await controller.trigger(goals=["AI"], allow_promotion=True)

        self.assertEqual(snapshot["status"], "blocked")
        self.assertEqual(snapshot["preflight_status"], "blocked")
        self.assertEqual(snapshot["attempt_count"], 1)
        self.assertTrue((state_dir / "autonomy_run_history.jsonl").exists())
        self.assertTrue((state_dir / "latest_autonomy_outcome_grade.json").exists())

    async def test_controller_scheduler_defers_outside_maintenance_window(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        controller = AutonomyRunController(state_dir=state_dir)

        with patch.object(
            controller,
            "_maintenance_window_state",
            return_value={
                "open": False,
                "label": "01:00-05:00 Asia/Bangkok",
                "next_open_at": "2026-04-06T01:00:00+00:00",
            },
        ):
            snapshot = await controller.trigger(goals=["AI"], allow_promotion=True, trigger_source="scheduler")

        self.assertEqual(snapshot["status"], "deferred")
        self.assertEqual(snapshot["defer_reason"], "outside_maintenance_window")
        self.assertEqual(snapshot["ops_policy"]["last_deferred_reason"], "outside_maintenance_window")

    async def test_controller_recovers_stale_running_status(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": "running",
            "run_id": "20260405T000000Z",
            "goals": ["AI"],
            "allow_promotion": True,
            "started_at": "2026-04-05T00:00:00+00:00",
            "message": "Autonomy cycle is running.",
            "attempt_count": 3,
        }
        (state_dir / "autonomy_run_status.json").write_text(json.dumps(payload), encoding="utf-8")

        controller = AutonomyRunController(state_dir=state_dir)
        snapshot = controller.snapshot()

        self.assertEqual(snapshot["status"], "interrupted")
        self.assertEqual(snapshot["recovery_action"], "controller_restart_detected")
        self.assertEqual(snapshot["attempt_count"], 3)
        self.assertEqual(snapshot["ops_policy"]["last_result_status"], "interrupted")

    async def test_controller_does_not_interrupt_recent_running_status_on_startup(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "status": "running",
            "run_id": "recent-run",
            "goals": ["AI"],
            "allow_promotion": True,
            "started_at": datetime.now(timezone.utc).isoformat(),
            "message": "Autonomy cycle is running.",
            "attempt_count": 3,
        }
        (state_dir / "autonomy_run_status.json").write_text(json.dumps(payload), encoding="utf-8")

        controller = AutonomyRunController(state_dir=state_dir)
        snapshot = controller.snapshot()

        self.assertEqual(snapshot["status"], "running")
        self.assertIsNone(snapshot["recovery_action"])
        self.assertFalse((state_dir / "latest_autonomy_lifecycle.json").exists())

    async def test_controller_failed_run_sets_cooldown(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        controller = AutonomyRunController(state_dir=state_dir)
        preflight_path = str(state_dir / "runtime_preflight.json")

        with patch.object(
            controller.preflight,
            "run",
            return_value={"overall_status": "healthy", "path": preflight_path},
        ):
            with patch(
                "ecosystem.runtime.autonomy_control.AutonomousEvolutionManager.run_cycle",
                new=AsyncMock(side_effect=RuntimeError("boom")),
            ):
                snapshot = await controller.trigger(goals=["AI"], allow_promotion=True, trigger_source="manual")
                await controller._task

        self.assertEqual(snapshot["status"], "running")
        latest = controller.snapshot()
        self.assertEqual(latest["status"], "failed")
        self.assertEqual(latest["ops_policy"]["last_result_status"], "failed")
        self.assertEqual(latest["ops_policy"]["consecutive_failures"], 1)
        self.assertIsNotNone(latest["ops_policy"]["cooldown_until"])

    async def test_controller_allows_degraded_preflight_and_continues_cycle(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        controller = AutonomyRunController(state_dir=state_dir)
        preflight_path = str(state_dir / "runtime_preflight.json")
        fake_result = SimpleNamespace(
            final_mode="research",
            autonomy_state_path=str(state_dir / "autonomy_state.json"),
            self_upgrade_report_path=None,
            research_pulse_report_path=str(state_dir / "research_pulse.md"),
        )

        with patch.object(
            controller.preflight,
            "run",
            return_value={"overall_status": "degraded", "path": preflight_path},
        ):
            with patch(
                "ecosystem.runtime.autonomy_control.AutonomousEvolutionManager.run_cycle",
                new=AsyncMock(return_value=fake_result),
            ):
                snapshot = await controller.trigger(goals=["AI"], allow_promotion=False, trigger_source="manual")
                await controller._task

        self.assertEqual(snapshot["status"], "running")
        latest = controller.snapshot()
        self.assertEqual(latest["status"], "completed")
        self.assertEqual(latest["preflight_status"], "degraded")
        self.assertEqual(latest["final_mode"], "research")

    def test_controller_runtime_zone_falls_back_to_utc_when_tzdata_is_missing(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"autonomy_control_{uuid.uuid4().hex}"
        controller = AutonomyRunController(state_dir=state_dir)

        with patch("ecosystem.runtime.autonomy_control.ZoneInfo", side_effect=ZoneInfoNotFoundError("missing")):
            zone = controller._runtime_zone()

        self.assertEqual(zone, timezone.utc)


class RuntimeOpsReporterTests(unittest.TestCase):
    def test_reporter_writes_daily_and_weekly_reports_when_forced(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)

        snapshot = reporter.tick(force_daily=True, force_weekly=True)

        self.assertTrue(Path(snapshot["latest_daily_report_path"]).exists())
        self.assertTrue(Path(snapshot["latest_weekly_audit_path"]).exists())
        self.assertFalse(snapshot["daily_overdue"])
        self.assertFalse(snapshot["weekly_overdue"])

    def test_reporter_marks_daily_overdue_after_due_hour(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)
        zone = reporter._runtime_zone()
        late_local = datetime.now(zone).replace(
            hour=settings.autonomy_daily_summary_hour_local,
            minute=30,
            second=0,
            microsecond=0,
        )
        if late_local < datetime.now(zone):
            late_local = late_local + timedelta(days=1)
        state = reporter._read_existing()
        previous_day = (late_local - timedelta(days=1)).date().isoformat()

        self.assertTrue(reporter._is_daily_overdue(state, late_local))
        state.latest_daily_report_date_local = previous_day
        self.assertTrue(reporter._is_daily_overdue(state, late_local))

    def test_reporter_refreshes_same_day_stale_daily_report(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)
        local_today = datetime.now(reporter._runtime_zone()).date().isoformat()
        daily_path = outputs_dir / f"daily_runtime_summary_{local_today.replace('-', '')}.md"
        daily_path.write_text(
            "\n".join(
                [
                    "# Daily Runtime Summary",
                    "",
                    f"- Local date: `{local_today}`",
                    "- Watchdog status: `unknown`",
                    "- Soak status: `unknown`",
                ]
            ),
            encoding="utf-8",
        )
        (state_dir / "runtime_ops_reports.json").write_text(
            json.dumps(
                {
                    "latest_daily_report_path": str(daily_path),
                    "latest_daily_report_date_local": local_today,
                    "latest_daily_report_generated_at": "2026-04-10T00:00:00+00:00",
                }
            ),
            encoding="utf-8",
        )
        (state_dir / "runtime_watchdog_status.json").write_text(
            json.dumps({"status": "healthy"}),
            encoding="utf-8",
        )
        (state_dir / "latest_soak_run.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (state_dir / "latest_office_flow_regression.json").write_text(
            json.dumps({"overall_status": "pass", "report_path": str(outputs_dir / "office_flow_regression.md")}),
            encoding="utf-8",
        )
        (state_dir / "latest_desktop_control_flow.json").write_text(
            json.dumps({"overall_status": "pass", "report_path": str(outputs_dir / "desktop_control_flow.md")}),
            encoding="utf-8",
        )
        (state_dir / "latest_capability_matrix.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (state_dir / "latest_canary_state.json").write_text(
            json.dumps({"status": "idle"}),
            encoding="utf-8",
        )

        reporter.tick()

        content = daily_path.read_text(encoding="utf-8")
        self.assertIn("- Watchdog status: `healthy`", content)
        self.assertIn("- Soak status: `pass`", content)
        self.assertIn("- Office flow regression: `pass`", content)
        self.assertIn("- Desktop control flow: `pass`", content)

    def test_reporter_surfaces_office_flow_regression_status_in_snapshot_and_bottlenecks(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)
        report_path = outputs_dir / "office_flow_regression.md"
        (state_dir / "latest_office_flow_regression.json").write_text(
            json.dumps(
                {
                    "overall_status": "degraded",
                    "summary": "Office flow regression: 6/8 cases passed.",
                    "report_path": str(report_path),
                }
            ),
            encoding="utf-8",
        )

        snapshot = reporter._build_runtime_snapshot(reporter._read_existing())

        self.assertEqual(snapshot["health"]["office_flow_regression_status"], "degraded")
        self.assertEqual(
            snapshot["autonomy"]["latest_report_paths"]["office_flow_regression_report_path"],
            str(report_path),
        )
        self.assertIn(
            "Office flow regression is not green",
            [item["title"] for item in snapshot["bottlenecks"]],
        )

    def test_reporter_surfaces_desktop_control_flow_status_in_snapshot_and_bottlenecks(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)
        report_path = outputs_dir / "desktop_control_flow.md"
        (state_dir / "latest_desktop_control_flow.json").write_text(
            json.dumps(
                {
                    "overall_status": "degraded",
                    "summary": "Desktop control flow regression: 6/8 cases passed.",
                    "report_path": str(report_path),
                }
            ),
            encoding="utf-8",
        )

        snapshot = reporter._build_runtime_snapshot(reporter._read_existing())

        self.assertEqual(snapshot["health"]["desktop_control_flow_status"], "degraded")
        self.assertEqual(
            snapshot["autonomy"]["latest_report_paths"]["desktop_control_flow_report_path"],
            str(report_path),
        )
        self.assertIn(
            "Desktop control flow regression is not green",
            [item["title"] for item in snapshot["bottlenecks"]],
        )

    def test_reporter_surfaces_desktop_confirmation_expiry_metrics_and_bottleneck(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)

        mismatch_event = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "output": {
                "evidence": {
                    "safety_event": "desktop_confirmation_expired",
                    "identity_mismatch": True,
                    "mismatch_field": "process_id",
                    "preview_process_id": 456,
                    "execution_process_id": 999,
                }
            },
        }
        (state_dir / "tool_execution_history.jsonl").write_text(
            json.dumps(mismatch_event, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        audit_dir = state_dir / "action_audit" / "desktop"
        audit_dir.mkdir(parents=True, exist_ok=True)
        latest_audit = audit_dir / "desktop-confirmation-tool-123.json"
        latest_audit.write_text(json.dumps({"record_id": "desktop-confirmation-tool-123"}), encoding="utf-8")

        snapshot = reporter._build_runtime_snapshot(reporter._read_existing())

        self.assertEqual(snapshot["health"]["desktop_confirmation_expired_24h"], 1)
        self.assertEqual(snapshot["desktop_control"]["expired_count_24h"], 1)
        self.assertEqual(snapshot["desktop_control"]["safety_events_24h"]["desktop_confirmation_expired"], 1)
        self.assertEqual(snapshot["desktop_control"]["latest_audit_record_path"], str(latest_audit))
        self.assertIn(
            "Desktop confirmation expiry detected",
            [item["title"] for item in snapshot["bottlenecks"]],
        )

    def test_reporter_surfaces_desktop_safety_taxonomy_counts(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)

        now = datetime.now(timezone.utc).isoformat()
        history = [
            {"updated_at": now, "output": {"evidence": {"safety_event": "foreground_window_mismatch"}}},
            {"updated_at": now, "output": {"evidence": {"safety_event": "target_not_visible"}}},
            {"updated_at": now, "output": {"evidence": {"safety_event": "desktop_session_detached"}}},
            {"updated_at": now, "output": {"evidence": {"safety_event": "ambiguous_target"}}},
        ]
        (state_dir / "tool_execution_history.jsonl").write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in history) + "\n",
            encoding="utf-8",
        )

        snapshot = reporter._build_runtime_snapshot(reporter._read_existing())

        self.assertEqual(snapshot["desktop_control"]["safety_events_24h"]["foreground_window_mismatch"], 1)
        self.assertEqual(snapshot["desktop_control"]["safety_events_24h"]["target_not_visible"], 1)
        self.assertEqual(snapshot["desktop_control"]["safety_events_24h"]["desktop_session_detached"], 1)
        self.assertEqual(snapshot["desktop_control"]["safety_events_24h"]["ambiguous_target"], 1)
        self.assertIn(
            "Desktop foreground mismatch detected",
            [item["title"] for item in snapshot["bottlenecks"]],
        )
        self.assertIn(
            "Desktop session detached",
            [item["title"] for item in snapshot["bottlenecks"]],
        )
        self.assertIn(
            "Desktop target visibility issues detected",
            [item["title"] for item in snapshot["bottlenecks"]],
        )
        self.assertIn(
            "Desktop ambiguous target blocked",
            [item["title"] for item in snapshot["bottlenecks"]],
        )

    def test_reporter_runtime_zone_falls_back_to_utc_when_tzdata_is_missing(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_reports_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"runtime_reports_out_{uuid.uuid4().hex}"
        reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)

        with patch("ecosystem.runtime.ops_reporter.ZoneInfo", side_effect=ZoneInfoNotFoundError("missing")):
            zone = reporter._runtime_zone()

        self.assertEqual(zone, timezone.utc)


if __name__ == "__main__":
    unittest.main()
