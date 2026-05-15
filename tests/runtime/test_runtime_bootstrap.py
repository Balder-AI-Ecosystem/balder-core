import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.runtime.bootstrap import RuntimeBootstrapManager


class RuntimeBootstrapTests(unittest.TestCase):
    def test_bootstrap_reports_healthy_when_docker_lab_is_already_ready(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_bootstrap_{uuid.uuid4().hex}"
        manager = RuntimeBootstrapManager(state_dir=state_dir)
        manager.settings = SimpleNamespace(
            lab_sandbox_mode="docker",
            lab_docker_image="jarvis-lab:latest",
            service_bootstrap_enabled=True,
            service_bootstrap_wait_seconds=10,
            service_bootstrap_poll_seconds=1,
            service_bootstrap_attempt_start_docker_desktop=True,
        )
        ready_status = SimpleNamespace(
            writable_lab_ready=True,
            effective_mode="docker",
            reason="docker_ready",
        )

        with patch.object(manager.lab_runtime, "inspect", return_value=(ready_status, str(state_dir / "lab_runtime.json"))):
            payload = manager.run(reason="supervisor_start")

        self.assertEqual(payload["overall_status"], "healthy")
        self.assertFalse(payload["bootstrap_needed"])
        self.assertEqual(payload["action"], "noop")
        self.assertEqual(payload["reason"], "docker_lab_ready")
        self.assertTrue(Path(payload["path"]).exists())

    def test_bootstrap_attempts_recovery_and_marks_healthy_after_docker_recovers(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"runtime_bootstrap_{uuid.uuid4().hex}"
        manager = RuntimeBootstrapManager(state_dir=state_dir)
        manager.settings = SimpleNamespace(
            lab_sandbox_mode="docker",
            lab_docker_image="jarvis-lab:latest",
            service_bootstrap_enabled=True,
            service_bootstrap_wait_seconds=3,
            service_bootstrap_poll_seconds=1,
            service_bootstrap_attempt_start_docker_desktop=True,
        )
        cold_status = SimpleNamespace(
            writable_lab_ready=False,
            effective_mode="subprocess",
            reason="docker_daemon_unavailable",
        )
        ready_status = SimpleNamespace(
            writable_lab_ready=True,
            effective_mode="docker",
            reason="docker_ready",
        )

        with patch.object(
            manager.lab_runtime,
            "inspect",
            side_effect=[
                (cold_status, str(state_dir / "lab_runtime.json")),
                (cold_status, str(state_dir / "lab_runtime.json")),
                (ready_status, str(state_dir / "lab_runtime.json")),
            ],
        ):
            with patch.object(manager, "_start_docker_desktop", return_value=(True, "docker desktop start requested")):
                with patch("ecosystem.runtime.bootstrap.time.sleep", return_value=None):
                    payload = manager.run(reason="supervisor_start")

        self.assertEqual(payload["overall_status"], "healthy")
        self.assertTrue(payload["bootstrap_needed"])
        self.assertEqual(payload["reason"], "docker_lab_recovered")
        self.assertEqual(payload["attempts"], 2)
        self.assertTrue(payload["action_succeeded"])

    def test_bootstrap_skips_when_docker_lab_is_not_requested(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"runtime_bootstrap_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            manager = RuntimeBootstrapManager(state_dir=state_dir)
            manager.settings = SimpleNamespace(
                lab_sandbox_mode="subprocess",
                lab_docker_image="jarvis-lab:latest",
                service_bootstrap_enabled=True,
                service_bootstrap_wait_seconds=5,
                service_bootstrap_poll_seconds=1,
                service_bootstrap_attempt_start_docker_desktop=True,
            )
            skipped_status = SimpleNamespace(
                writable_lab_ready=False,
                effective_mode="subprocess",
                reason="docker_mode_not_requested",
            )

            with patch.object(
                manager.lab_runtime,
                "inspect",
                return_value=(skipped_status, str(state_dir / "lab_runtime.json")),
            ):
                payload = manager.run(reason="manual")

            self.assertEqual(payload["overall_status"], "skipped")
            self.assertEqual(payload["action"], "skipped")
            self.assertFalse(payload["docker_requested"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
