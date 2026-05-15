import json
import shutil
import subprocess
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.runtime.service_recovery import RuntimeServiceRecoveryManager


class RuntimeServiceRecoveryTests(unittest.TestCase):
    def test_recovery_reports_healthy_when_service_is_reachable(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"service_recovery_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            (state_dir / "runtime_service_status.json").write_text(
                json.dumps({"status": "running"}),
                encoding="utf-8",
            )
            manager = RuntimeServiceRecoveryManager(state_dir=state_dir)
            manager.settings = SimpleNamespace(
                service_port=8002,
                service_task_name="JARVIS Runtime Stack",
                service_recovery_start_grace_seconds=1,
            )

            with patch.object(manager, "_health_reachable", return_value=True):
                with patch.object(manager, "_scheduled_task_state", return_value="Running"):
                    with patch.object(
                        manager,
                        "_login_autostart_status",
                        return_value=("missing", "missing", "scheduled_task", True),
                    ):
                        payload = manager.run(trigger_reason="test", start_if_needed=False)

            self.assertEqual(payload["overall_status"], "healthy")
            self.assertFalse(payload["start_attempted"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_recovery_starts_task_and_marks_recovered(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"service_recovery_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            manager = RuntimeServiceRecoveryManager(state_dir=state_dir)
            manager.settings = SimpleNamespace(
                service_port=8002,
                service_task_name="JARVIS Runtime Stack",
                service_recovery_start_grace_seconds=1,
            )

            with patch.object(manager, "_health_reachable", side_effect=[False, True]):
                with patch.object(manager, "_scheduled_task_state", side_effect=["Ready", "Running"]):
                    with patch.object(
                        manager,
                        "_login_autostart_status",
                        return_value=("missing", "missing", "scheduled_task", True),
                    ):
                        with patch.object(manager, "_start_scheduled_task", return_value=(True, "started")):
                            with patch("ecosystem.runtime.service_recovery.time.sleep", return_value=None):
                                payload = manager.run(trigger_reason="test", start_if_needed=True)

            self.assertEqual(payload["overall_status"], "recovered")
            self.assertTrue(payload["start_attempted"])
            self.assertTrue(payload["start_succeeded"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_recovery_marks_blocked_when_task_start_fails(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"service_recovery_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            manager = RuntimeServiceRecoveryManager(state_dir=state_dir)
            manager.settings = SimpleNamespace(
                service_port=8002,
                service_task_name="JARVIS Runtime Stack",
                service_recovery_start_grace_seconds=1,
                root_dir=settings.root_dir,
            )

            with patch.object(manager, "_health_reachable", return_value=False):
                with patch.object(manager, "_scheduled_task_state", return_value="Ready"):
                    with patch.object(
                        manager,
                        "_login_autostart_status",
                        return_value=("missing", "missing", "scheduled_task", True),
                    ):
                        with patch.object(manager, "_start_scheduled_task", return_value=(False, "denied")):
                            with patch.object(manager, "_start_direct_supervisor", return_value=(False, "direct denied")):
                                payload = manager.run(trigger_reason="test", start_if_needed=True)

            self.assertEqual(payload["overall_status"], "blocked")
            self.assertEqual(payload["reason"], "direct_supervisor_start_failed")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_task_state_falls_back_to_schtasks_when_powershell_reports_missing(self) -> None:
        manager = RuntimeServiceRecoveryManager(state_dir=Path.cwd())
        with patch.object(manager, "_scheduled_task_state_via_powershell", return_value="missing"):
            with patch.object(manager, "_scheduled_task_state_via_schtasks", return_value="Running"):
                self.assertEqual(manager._scheduled_task_state("JARVIS Runtime Stack"), "Running")

    def test_schtasks_parser_extracts_status(self) -> None:
        manager = RuntimeServiceRecoveryManager(state_dir=Path.cwd())
        completed = subprocess.CompletedProcess(
            args=["schtasks.exe"],
            returncode=0,
            stdout="TaskName: \\JARVIS Runtime Stack\nStatus: Running\n",
            stderr="",
        )
        with patch("ecosystem.runtime.service_recovery.subprocess.run", return_value=completed):
            self.assertEqual(manager._scheduled_task_state_via_schtasks("JARVIS Runtime Stack"), "Running")

    def test_start_scheduled_task_falls_back_to_schtasks(self) -> None:
        manager = RuntimeServiceRecoveryManager(state_dir=Path.cwd())
        with patch(
            "ecosystem.runtime.service_recovery.subprocess.run",
            side_effect=[
                subprocess.CompletedProcess(
                    args=["powershell.exe"],
                    returncode=1,
                    stdout="",
                    stderr="Access is denied.",
                ),
                subprocess.CompletedProcess(
                    args=["schtasks.exe"],
                    returncode=0,
                    stdout="SUCCESS: Attempted to run the scheduled task.",
                    stderr="",
                ),
            ],
        ):
            success, detail = manager._start_scheduled_task("JARVIS Runtime Stack")

        self.assertTrue(success)
        self.assertIn("Attempted to run the scheduled task", detail)

    def test_recovery_starts_direct_supervisor_when_task_is_missing(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"service_recovery_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            manager = RuntimeServiceRecoveryManager(state_dir=state_dir)
            manager.settings = SimpleNamespace(
                service_port=8002,
                service_task_name="JARVIS Runtime Stack",
                service_recovery_start_grace_seconds=1,
                root_dir=settings.root_dir,
            )

            with patch.object(manager, "_health_reachable", side_effect=[False, True]):
                with patch.object(manager, "_scheduled_task_state", return_value="missing"):
                    with patch.object(
                        manager,
                        "_login_autostart_status",
                        return_value=("missing", "missing", "missing", False),
                    ):
                        with patch.object(
                            manager,
                            "_start_direct_supervisor",
                            return_value=(True, "direct-started"),
                        ):
                            with patch("ecosystem.runtime.service_recovery.time.sleep", return_value=None):
                                payload = manager.run(trigger_reason="test", start_if_needed=True)

            self.assertEqual(payload["overall_status"], "recovered")
            self.assertEqual(payload["recovery_action"], "start_direct_supervisor")
            self.assertTrue(payload["start_succeeded"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_recovery_reports_startup_launcher_as_login_autostart_fallback(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"service_recovery_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            manager = RuntimeServiceRecoveryManager(state_dir=state_dir)
            manager.settings = SimpleNamespace(
                service_port=8002,
                service_task_name="JARVIS Runtime Stack",
                service_recovery_task_name="JARVIS Runtime Recovery",
                service_recovery_start_grace_seconds=1,
            )

            with patch.object(manager, "_health_reachable", return_value=True):
                with patch.object(manager, "_scheduled_task_state", return_value="missing"):
                    with patch.object(
                        manager,
                        "_login_autostart_status",
                        return_value=("active", "active", "startup_launcher", True),
                    ):
                        payload = manager.run(trigger_reason="test", start_if_needed=False)

            self.assertTrue(payload["login_autostart_ready"])
            self.assertEqual(payload["login_autostart_mode"], "startup_launcher")
            self.assertEqual(payload["runtime_startup_launcher_state"], "active")
            self.assertEqual(payload["recovery_startup_launcher_state"], "active")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
