import shutil
import threading
import time
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import GuiBrokerClient, GuiBrokerService


class GuiBrokerTests(unittest.TestCase):
    def test_broker_client_receives_response_from_service(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"gui_broker_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            client = GuiBrokerClient(state_dir=state_dir)
            service = GuiBrokerService(
                state_dir=state_dir,
                process_request=lambda payload: {
                    "status": "completed",
                    "detail": "processed",
                    "evidence": {"action": payload.get("action")},
                },
            )

            result_holder: dict[str, object] = {}

            def submit_request() -> None:
                result_holder["payload"] = client.submit(
                    {"action": "list_windows", "target": "fixture"},
                    timeout_seconds=5,
                )

            thread = threading.Thread(target=submit_request)
            thread.start()

            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not list(client.requests_dir.glob("*.json")):
                time.sleep(0.1)

            processed = service.process_pending_once()
            thread.join(timeout=5)

            self.assertEqual(processed, 1)
            self.assertIn("payload", result_holder)
            self.assertEqual(result_holder["payload"]["status"], "completed")
            self.assertEqual(result_holder["payload"]["evidence"]["action"], "list_windows")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_broker_snapshot_reports_running_status(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"gui_broker_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            service = GuiBrokerService(
                state_dir=state_dir,
                process_request=lambda payload: {"status": "completed", "detail": "ok", "evidence": {}},
            )
            service.process_pending_once()
            service._write_status(status="running", detail="ready")

            snapshot = GuiBrokerClient(state_dir=state_dir).snapshot()

            self.assertEqual(snapshot["status"], "running")
            self.assertTrue(snapshot["available"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_broker_status_records_session_diagnostics(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"gui_broker_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            service = GuiBrokerService(
                state_dir=state_dir,
                process_request=lambda payload: {"status": "completed", "detail": "ok", "evidence": {}},
            )
            with unittest.mock.patch("ecosystem.domains.desktop_control.gui_broker._process_session_id", return_value=1):
                with unittest.mock.patch("ecosystem.domains.desktop_control.gui_broker._active_console_session_id", return_value=1):
                    service._write_status(status="running", detail="ready")

            snapshot = GuiBrokerClient(state_dir=state_dir).snapshot()

            self.assertEqual(snapshot["session_id"], 1)
            self.assertEqual(snapshot["active_console_session_id"], 1)
            self.assertTrue(snapshot["attached_to_active_session"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
