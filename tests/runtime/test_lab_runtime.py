import json
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.runtime.orchestrator_route_stage import cached_lab_runtime_block
from ecosystem.skills.lab_runtime import LabRuntimeInspector
from ecosystem.skills.sandbox import SandboxRunner


class LabRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def test_lab_runtime_inspector_reports_missing_docker(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"lab_runtime_state_{uuid.uuid4().hex}"
        inspector = LabRuntimeInspector(state_dir=state_dir)
        status, path = inspector.inspect(requested_mode="docker", docker_image="python:3.10-slim")

        self.assertFalse(status.writable_lab_ready)
        self.assertEqual(status.effective_mode, "subprocess")
        self.assertTrue(Path(path).exists())

    async def test_sandbox_runner_returns_clear_error_when_docker_requested_but_unavailable(self) -> None:
        runner = SandboxRunner(mode="docker", docker_image="python:3.10-slim", persist_runtime_state=False)
        settings = get_settings()
        result = await runner.execute_code("print('hello')", settings.tmp_dir / f"lab_exec_{uuid.uuid4().hex}")

        self.assertFalse(result["success"])
        self.assertIn("Docker-backed LAB was requested but is not ready", result["error"])

    def test_lab_runtime_state_is_json(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"lab_runtime_json_{uuid.uuid4().hex}"
        inspector = LabRuntimeInspector(state_dir=state_dir)
        _, path = inspector.inspect(requested_mode="subprocess", docker_image="python:3.10-slim")
        payload = json.loads(Path(path).read_text(encoding="utf-8"))

        self.assertIn("effective_mode", payload)
        self.assertIn("reason", payload)
        self.assertIn("docker_image_available", payload)

    def test_cached_lab_runtime_block_ignores_mode_mismatched_cache(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"lab_runtime_cached_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "lab_runtime.json").write_text(
            json.dumps(
                {
                    "requested_mode": "subprocess",
                    "effective_mode": "subprocess",
                    "writable_lab_ready": False,
                    "supports_self_mutation": False,
                    "reason": "docker_mode_not_requested",
                }
            ),
            encoding="utf-8",
        )

        block = cached_lab_runtime_block(
            SimpleNamespace(state_dir=state_dir, lab_sandbox_mode="docker"),
            {"endpoint": "lab.sandbox.run", "requires_execution": True},
        )

        self.assertIsNone(block)

    @patch("ecosystem.skills.lab_runtime.subprocess.run")
    def test_lab_runtime_requires_local_image_for_ready_state(self, mock_run) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"lab_runtime_image_{uuid.uuid4().hex}"
        inspector = LabRuntimeInspector(state_dir=state_dir)
        mock_run.side_effect = [
            unittest.mock.Mock(returncode=0, stdout="Docker version 26.0.0", stderr=""),
            unittest.mock.Mock(returncode=0, stdout='{"Client":{"Version":"26.0.0"}}', stderr=""),
            unittest.mock.Mock(returncode=1, stdout="", stderr="Error: No such image"),
            unittest.mock.Mock(returncode=0, stdout="Default Version: 2", stderr=""),
        ]

        status, _ = inspector.inspect(requested_mode="docker", docker_image="jarvis-lab:latest")

        self.assertEqual(status.effective_mode, "subprocess")
        self.assertFalse(status.writable_lab_ready)
        self.assertEqual(status.reason, "docker_image_missing")

    @patch("ecosystem.skills.lab_runtime.subprocess.run")
    def test_lab_runtime_normalizes_wsl_error_text(self, mock_run) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"lab_runtime_wsl_{uuid.uuid4().hex}"
        inspector = LabRuntimeInspector(state_dir=state_dir)
        mock_run.side_effect = [
            unittest.mock.Mock(returncode=0, stdout="Docker version 26.0.0", stderr=""),
            unittest.mock.Mock(
                returncode=1,
                stdout="",
                stderr="permission denied while trying to connect to the docker API",
            ),
            unittest.mock.Mock(
                returncode=1,
                stdout="",
                stderr="A\x00c\x00c\x00e\x00s\x00s\x00 \x00i\x00s\x00 \x00d\x00e\x00n\x00i\x00e\x00d\x00.\x00 \x00E\x00r\x00r\x00o\x00r\x00 \x00c\x00o\x00d\x00e\x00:\x00 \x00W\x00s\x00l\x00/\x00E\x00_\x00A\x00C\x00C\x00E\x00S\x00S\x00D\x00E\x00N\x00I\x00E\x00D\x00",
            ),
        ]

        status, _ = inspector.inspect(requested_mode="docker", docker_image="jarvis-lab:latest")

        self.assertEqual(status.effective_mode, "subprocess")
        self.assertFalse(status.writable_lab_ready)
        self.assertNotIn("\x00", status.reason)
        self.assertIn("Wsl/E_ACCESSDENIED", status.reason)


if __name__ == "__main__":
    unittest.main()
