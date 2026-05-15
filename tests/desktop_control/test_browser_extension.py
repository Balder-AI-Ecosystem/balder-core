import shutil
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import BrowserExtensionBridge


class BrowserExtensionBridgeTests(unittest.TestCase):
    def test_update_session_and_snapshot_report_available(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)

            session = bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Log in to Facebook",
                    "elements": [{"tag": "button", "label": "Create new account", "type": ""}],
                }
            )
            snapshot = bridge.snapshot()

            self.assertEqual(session["session_id"], "tab-1")
            self.assertTrue(snapshot["available"])
            self.assertEqual(snapshot["session"]["title"], "Facebook")
            self.assertEqual(snapshot["pending_commands"], 0)
            self.assertEqual(snapshot["last_session_event"], "initial_session")
            self.assertEqual(snapshot["session_updates"], 1)
            self.assertEqual(len(snapshot["recent_sessions"]), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_click_and_complete_command_round_trip(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )

            pending = bridge._enqueue_command(  # type: ignore[attr-defined]
                command_type="click_text",
                payload={"label": "Create new account", "label_variants": ["Create new account"]},
                target_url="https://www.facebook.com/",
                title_hint="Facebook",
                wait_for_completion=False,
                timeout_seconds=5,
            )
            self.assertIsNotNone(pending)
            assert pending is not None

            next_command = bridge.next_command(
                session_id="tab-1",
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )
            self.assertEqual(next_command["command_type"], "click_text")

            completed = bridge.complete_command(
                str(next_command["command_id"]),
                status="completed",
                session_id="tab-1",
                detail="clicked",
                evidence={"matched_text": "Create new account", "ui_changed": True},
            )

            self.assertEqual(completed["status"], "completed")
            self.assertTrue(completed["evidence"]["ui_changed"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_observe_page_returns_matching_session_snapshot(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "url": "https://drive.google.com/",
                    "title": "Google Drive",
                    "visible_text": "My Drive Shared with me",
                    "elements": [{"tag": "button", "label": "New", "type": ""}],
                }
            )

            result = bridge.observe_page(
                target_url="https://drive.google.com/",
                title_hint="drive",
                timeout_seconds=5,
            )

            self.assertIsNotNone(result)
            assert result is not None
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["evidence"]["model"], "browser_extension")
            self.assertIn("My Drive", result["evidence"]["visible_text"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_next_command_does_not_redeliver_recent_dispatched_command(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )

            pending = bridge._enqueue_command(  # type: ignore[attr-defined]
                command_type="click_text",
                payload={"label": "Create new account", "label_variants": ["Create new account"]},
                target_url="https://www.facebook.com/",
                title_hint="Facebook",
                wait_for_completion=False,
                timeout_seconds=10,
            )
            assert pending is not None

            first = bridge.next_command(
                session_id="tab-1",
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )
            second = bridge.next_command(
                session_id="tab-1",
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )

            self.assertEqual(first["status"], "dispatched")
            self.assertEqual(first["dispatch_count"], 1)
            self.assertEqual(second, {})
            snapshot = bridge.snapshot()
            self.assertEqual(snapshot["pending_commands"], 0)
            self.assertEqual(snapshot["inflight_commands"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_stale_dispatched_command_is_requeued_and_redispatched(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(
                state_dir=state_dir,
                root_dir=root,
                command_retry_after_seconds=2,
            )
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )

            pending = bridge._enqueue_command(  # type: ignore[attr-defined]
                command_type="click_text",
                payload={"label": "Create new account", "label_variants": ["Create new account"]},
                target_url="https://www.facebook.com/",
                title_hint="Facebook",
                wait_for_completion=False,
                timeout_seconds=10,
            )
            assert pending is not None
            first = bridge.next_command(
                session_id="tab-1",
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )
            commands = bridge._read_commands()  # type: ignore[attr-defined]
            commands[0]["dispatched_at"] = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
            bridge._write_commands(commands)  # type: ignore[attr-defined]

            second = bridge.next_command(
                session_id="tab-1",
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )

            self.assertEqual(first["dispatch_count"], 1)
            self.assertEqual(second["status"], "dispatched")
            self.assertEqual(second["dispatch_count"], 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_next_command_allows_session_handoff_with_same_browser_context(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "tab_id": 21,
                    "window_id": 9,
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )

            pending = bridge._enqueue_command(  # type: ignore[attr-defined]
                command_type="click_text",
                payload={"label": "Create new account", "label_variants": ["Create new account"]},
                target_url="https://www.facebook.com/",
                title_hint="Facebook",
                wait_for_completion=False,
                timeout_seconds=10,
            )
            assert pending is not None

            next_command = bridge.next_command(
                session_id="tab-2",
                browser_name="coccoc",
                tab_id=21,
                window_id=9,
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )

            self.assertEqual(next_command["status"], "dispatched")
            self.assertEqual(next_command["session_id"], "tab-2")
            self.assertEqual(next_command["session_key"], "coccoc:9:21")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_snapshot_marks_session_disconnected_when_stale(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root, session_max_age_seconds=5)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "tab_id": 21,
                    "window_id": 9,
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )
            session = bridge._read_json(bridge.session_path, {})  # type: ignore[attr-defined]
            session["updated_at"] = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
            bridge._write_json(bridge.session_path, session)  # type: ignore[attr-defined]

            snapshot = bridge.snapshot()

            self.assertFalse(snapshot["available"])
            self.assertEqual(snapshot["status"], "stale")
            self.assertEqual(snapshot["last_session_event"], "session_disconnected")
            self.assertEqual(snapshot["disconnect_count"], 1)
            self.assertIsNotNone(snapshot["last_disconnect_at"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_update_session_requeues_inflight_command_after_reconnect(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root, session_max_age_seconds=5)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "tab_id": 21,
                    "window_id": 9,
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )

            pending = bridge._enqueue_command(  # type: ignore[attr-defined]
                command_type="click_text",
                payload={"label": "Create new account", "label_variants": ["Create new account"]},
                target_url="https://www.facebook.com/",
                title_hint="Facebook",
                wait_for_completion=False,
                timeout_seconds=10,
            )
            assert pending is not None
            first = bridge.next_command(
                session_id="tab-1",
                browser_name="coccoc",
                tab_id=21,
                window_id=9,
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )
            self.assertEqual(first["status"], "dispatched")

            session = bridge._read_json(bridge.session_path, {})  # type: ignore[attr-defined]
            session["updated_at"] = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
            bridge._write_json(bridge.session_path, session)  # type: ignore[attr-defined]
            stale_snapshot = bridge.snapshot()
            self.assertEqual(stale_snapshot["last_session_event"], "session_disconnected")

            updated_session = bridge.update_session(
                {
                    "session_id": "tab-2",
                    "browser_name": "coccoc",
                    "tab_id": 21,
                    "window_id": 9,
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )
            refreshed = bridge._find_command(str(pending["command_id"]))  # type: ignore[attr-defined]

            self.assertEqual(updated_session["session_event"], "session_reconnect")
            self.assertEqual(updated_session["recovered_commands"], 1)
            assert refreshed is not None
            self.assertEqual(refreshed["status"], "pending")
            self.assertEqual(refreshed["session_id"], "tab-2")
            self.assertEqual(refreshed["recovery_event"], "session_reconnect")

            second = bridge.next_command(
                session_id="tab-2",
                browser_name="coccoc",
                tab_id=21,
                window_id=9,
                page_url="https://www.facebook.com/",
                page_title="Facebook",
            )
            snapshot = bridge.snapshot()

            self.assertEqual(second["status"], "dispatched")
            self.assertEqual(second["dispatch_count"], 2)
            self.assertEqual(snapshot["reconnect_count"], 1)
            self.assertEqual(snapshot["recovered_commands"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_expired_command_is_marked_failed_in_snapshot(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.update_session(
                {
                    "session_id": "tab-1",
                    "browser_name": "coccoc",
                    "url": "https://www.facebook.com/",
                    "title": "Facebook",
                    "visible_text": "Create new account",
                }
            )

            pending = bridge._enqueue_command(  # type: ignore[attr-defined]
                command_type="click_text",
                payload={"label": "Create new account", "label_variants": ["Create new account"]},
                target_url="https://www.facebook.com/",
                title_hint="Facebook",
                wait_for_completion=False,
                timeout_seconds=10,
            )
            assert pending is not None
            commands = bridge._read_commands()  # type: ignore[attr-defined]
            commands[0]["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
            bridge._write_commands(commands)  # type: ignore[attr-defined]

            snapshot = bridge.snapshot()
            refreshed = bridge._find_command(str(pending["command_id"]))  # type: ignore[attr-defined]

            self.assertEqual(snapshot["failed_commands"], 1)
            assert refreshed is not None
            self.assertEqual(refreshed["status"], "failed")
            self.assertEqual(refreshed["failure_category"], "timeout")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_snapshot_tolerates_non_utf8_session_file(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.runtime_dir.mkdir(parents=True, exist_ok=True)
            payload = '{"updated_at":"2026-04-17T00:00:00+00:00","session_id":"tab-1","url":"https://www.facebook.com/","title":"C\u00b4oc C\u00b4oc"}'
            bridge.session_path.write_bytes(payload.encode("cp1252"))

            snapshot = bridge.snapshot()

            self.assertFalse(snapshot["available"])
            self.assertEqual(snapshot["status"], "stale")
            self.assertEqual(snapshot["session"]["session_id"], "tab-1")
            self.assertEqual(snapshot["session"]["url"], "https://www.facebook.com/")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_snapshot_tolerates_trailing_garbage_after_valid_session_json(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_extension_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserExtensionBridge(state_dir=state_dir, root_dir=root)
            bridge.runtime_dir.mkdir(parents=True, exist_ok=True)
            payload = (
                '{\n'
                '  "updated_at": "2026-04-17T16:29:16+00:00",\n'
                '  "session_id": "tab-1",\n'
                '  "url": "https://www.facebook.com/",\n'
                '  "title": "Facebook"\n'
                '}\n'
                '{"url":"https://hhpanda.st/","title":"HHPanda"}'
            )
            bridge.session_path.write_text(payload, encoding="utf-8")

            snapshot = bridge.snapshot()

            self.assertEqual(snapshot["session"]["session_id"], "tab-1")
            self.assertEqual(snapshot["session"]["url"], "https://www.facebook.com/")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
