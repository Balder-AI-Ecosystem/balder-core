import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import ToolActionManager, ToolActionRequest


class ToolActionManagerTests(unittest.TestCase):
    def test_tool_action_manager_reuses_injected_browser_automation_module(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            fake_extension = SimpleNamespace(snapshot=lambda: {"status": "running", "available": True})
            fake_debug = SimpleNamespace(snapshot=lambda: {"status": "running", "available": True})
            fake_gui_client = SimpleNamespace(
                snapshot=lambda: {"status": "running", "available": True},
                is_available=lambda: False,
                submit=lambda *args, **kwargs: {"status": "completed", "detail": "ok", "evidence": {}},
            )
            fake_browser_module = SimpleNamespace(
                extension_bridge=fake_extension,
                debug_bridge=fake_debug,
                gui_broker_client=fake_gui_client,
                extension_snapshot=lambda: {"status": "running", "available": True},
                debug_snapshot=lambda: {"status": "running", "available": True},
                gui_broker_snapshot=lambda: {"status": "running", "available": True},
            )

            manager = ToolActionManager(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                browser_automation_module=fake_browser_module,
            )

            self.assertIs(manager.browser_extension_bridge, fake_extension)
            self.assertIs(manager.browser_debug_bridge, fake_debug)
            self.assertEqual(manager.browser_extension_snapshot()["status"], "running")
            self.assertEqual(manager.gui_broker_snapshot()["status"], "running")
            self.assertEqual(manager.browser_debug_snapshot()["status"], "running")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_tool_action_manager_reuses_injected_connectors_module(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            fake_connector_manager = SimpleNamespace(
                status=lambda name: SimpleNamespace(
                    name=name,
                    label=name,
                    enabled=True,
                    status="ready",
                    auth_status="configured",
                    credentials_path="client_secret.json",
                    token_path=f"{name}.json",
                    credentials_exists=True,
                    token_exists=True,
                    scopes=[],
                    detail="ready",
                ),
                drive_list_files=lambda **kwargs: {"query": "", "files": []},
                gmail_list_labels=lambda **kwargs: {"labels": []},
            )
            fake_connectors_module = SimpleNamespace(
                google_workspace=fake_connector_manager,
                runtime_snapshot=lambda: {"status": "partial", "available": True},
                google_workspace_refresh=lambda: {
                    "overall_status": "ready",
                    "connector_count": 2,
                    "ready_count": 2,
                    "enabled_count": 2,
                    "items": [
                        {"name": "google_drive", "status": "ready", "auth_status": "configured"},
                        {"name": "gmail", "status": "ready", "auth_status": "configured"},
                    ],
                },
            )

            manager = ToolActionManager(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                connectors_module=fake_connectors_module,
            )

            self.assertIs(manager.connectors_module, fake_connectors_module)
            self.assertIs(manager.adapters["google_drive"].connector_manager, fake_connector_manager)
            self.assertIs(manager.adapters["gmail"].connector_manager, fake_connector_manager)
            self.assertEqual(manager.connectors_snapshot()["status"], "partial")
            self.assertTrue(manager.contracts["google_drive"].enabled)
            self.assertTrue(manager.contracts["gmail"].enabled)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_google_drive_blocked_when_connector_not_configured(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            result = manager.execute(
                ToolActionRequest(adapter_name="google_drive", action="list_files")
            )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("not available", result["detail"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_google_drive_list_files_executes_when_connector_ready(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail"}', encoding="utf-8")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(
                manager,
                "_execute_external_skill_if_available",
                return_value=None,
            ), patch.object(
                manager.adapters["google_drive"].connector_manager,
                "drive_list_files",
                return_value={"query": "Spec", "files": [{"id": "file-1", "name": "Spec"}]},
            ) as mocked:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="google_drive",
                        action="list_files",
                        parameters={"query": "Spec", "page_size": 5},
                    )
                )

            self.assertTrue(manager.contracts["google_drive"].enabled)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["files"][0]["name"], "Spec")
            mocked.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_google_drive_contract_refreshes_after_files_appear(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            self.assertFalse(manager.contracts["google_drive"].enabled)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail"}', encoding="utf-8")

            with patch.object(
                manager,
                "_execute_external_skill_if_available",
                return_value=None,
            ), patch.object(
                manager.adapters["google_drive"].connector_manager,
                "drive_list_files",
                return_value={"query": "", "files": [{"id": "file-1", "name": "Spec"}]},
            ) as mocked:
                result = manager.execute(
                    ToolActionRequest(adapter_name="google_drive", action="list_files")
                )

            self.assertEqual(result["status"], "completed")
            self.assertTrue(manager.contracts["google_drive"].enabled)
            mocked.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gmail_list_labels_executes_when_connector_ready(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail"}', encoding="utf-8")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(
                manager,
                "_execute_external_skill_if_available",
                return_value=None,
            ), patch.object(
                manager.adapters["gmail"].connector_manager,
                "gmail_list_labels",
                return_value={"labels": [{"id": "INBOX", "name": "INBOX"}]},
            ) as mocked:
                result = manager.execute(
                    ToolActionRequest(adapter_name="gmail", action="list_labels")
                )

            self.assertTrue(manager.contracts["gmail"].enabled)
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["labels"][0]["name"], "INBOX")
            mocked.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gmail_list_labels_prefers_external_skill_repo_when_available(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail"}', encoding="utf-8")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch(
                "ecosystem.domains.connectors.google_workspace.GoogleWorkspaceConnectorManager.gmail_list_labels",
                return_value={"labels": [{"id": "INBOX", "name": "INBOX"}]},
            ) as external_runner, patch.object(
                manager.adapters["gmail"],
                "execute",
            ) as local_execute:
                result = manager.execute(
                    ToolActionRequest(adapter_name="gmail", action="list_labels")
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["labels"][0]["name"], "INBOX")
            external_runner.assert_called_once()
            local_execute.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_confirmation_flow_fetches_local_fixture(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            fixture = outputs_dir / "page.html"
            fixture.write_text("<html><head><title>Local Fixture</title></head><body>hello</body></html>", encoding="utf-8")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            pending = manager.execute(
                ToolActionRequest(adapter_name="web_browser", action="fetch", target=str(fixture))
            )
            executed = manager.execute(
                ToolActionRequest(
                    adapter_name="web_browser",
                    action="fetch",
                    confirmation_token=pending["confirmation_token"],
                    confirmed=True,
                )
            )

            self.assertEqual(pending["status"], "awaiting_confirmation")
            self.assertEqual(executed["status"], "completed")
            self.assertEqual(executed["output"]["evidence"]["title"], "Local Fixture")
            self.assertIn("hello", executed["output"]["evidence"]["content_text"])
            self.assertEqual(manager.pending_confirmations()["count"], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_fetch_ignores_dead_proxy_environment(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            response = Mock()
            response.__enter__ = Mock(return_value=response)
            response.__exit__ = Mock(return_value=None)
            response.read.return_value = b"<html><head><title>Example Domain</title></head><body>Example Domain</body></html>"
            opener = Mock()
            opener.open.return_value = response

            with patch(
                "ecosystem.domains.desktop_control.browser_tool_adapter.urllib.request.build_opener",
                return_value=opener,
            ) as build_opener, patch(
                "ecosystem.domains.desktop_control.browser_tool_adapter.urllib.request.ProxyHandler",
                return_value="no-proxy-handler",
            ) as proxy_handler:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="web_browser",
                        action="fetch",
                        target="https://example.com",
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["title"], "Example Domain")
            proxy_handler.assert_called_once_with({})
            build_opener.assert_called_once_with("no-proxy-handler")
            opener.open.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_dry_run_returns_preview_without_pending_confirmation(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            fixture = outputs_dir / "page.html"
            fixture.write_text("<html><head><title>Local Fixture</title></head></html>", encoding="utf-8")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            preview = manager.execute(
                ToolActionRequest(adapter_name="web_browser", action="open_url", target=str(fixture), dry_run=True)
            )

            self.assertEqual(preview["status"], "preview")
            self.assertEqual(manager.pending_confirmations()["count"], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_execution_payload_includes_shared_task_request_and_result_contracts(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            fixture = outputs_dir / "page.html"
            fixture.write_text("<html><head><title>Local Fixture</title></head></html>", encoding="utf-8")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            preview = manager.execute(
                ToolActionRequest(adapter_name="web_browser", action="open_url", target=str(fixture), dry_run=True)
            )

            self.assertEqual(preview["task_request"]["task_id"], preview["request_id"])
            self.assertEqual(preview["task_request"]["capability"], "web_browser.open_url")
            self.assertEqual(preview["task_request"]["risk_class"], "external_side_effect")
            self.assertEqual(preview["task_result"]["task_id"], preview["request_id"])
            self.assertEqual(preview["task_result"]["status"], "preview")
            self.assertEqual(preview["task_result"]["module_name"], "web_browser")
            self.assertEqual(preview["task_result"]["capability"], "web_browser.open_url")
            self.assertIn("preview", preview["task_result"]["artifacts"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_unknown_capability_is_blocked_by_module_manifest_registry(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            result = manager.execute(ToolActionRequest(adapter_name="web_browser", action="nonexistent", dry_run=True))

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["failure_category"], "tool_unavailable")
            self.assertIn("Capability is not registered", result["detail"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_open_url_prefers_direct_browser_process_before_windows_shell_on_windows(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            launched_process = unittest.mock.Mock()
            launched_process.pid = 12345

            with patch.object(manager.adapters["web_browser"].debug_bridge, "open_url", return_value=None):
                with patch("ecosystem.domains.desktop_control.browser_tool_adapter.os.name", "nt"):
                    with patch.object(
                        manager.adapters["web_browser"],
                        "_windows_browser_candidates",
                        return_value=[("C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe", ["--new-window", "https://www.youtube.com"])],
                    ):
                        with patch("ecosystem.domains.desktop_control.browser_tool_adapter.Path.exists", return_value=True):
                            with patch("ecosystem.domains.desktop_control.browser_tool_adapter.subprocess.Popen", return_value=launched_process) as popen:
                                with patch("ecosystem.domains.desktop_control.browser_tool_adapter.os.startfile") as startfile:
                                    with patch("ecosystem.domains.desktop_control.browser_tool_adapter.webbrowser.open") as web_open:
                                        result = manager.execute(
                                            ToolActionRequest(
                                                adapter_name="web_browser",
                                                action="open_url",
                                                target="https://www.youtube.com",
                                                policy_approved=True,
                                            )
                                        )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["launcher"], "browser_process")
            self.assertEqual(result["output"]["evidence"]["pid"], launched_process.pid)
            popen.assert_called_once()
            startfile.assert_not_called()
            web_open.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_open_url_falls_back_to_windows_shell_when_direct_browser_launch_fails(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            launched_process = unittest.mock.Mock()
            launched_process.pid = 12345

            with patch.object(manager.adapters["web_browser"].debug_bridge, "open_url", return_value=None):
                with patch("ecosystem.domains.desktop_control.browser_tool_adapter.os.name", "nt"):
                    with patch.object(
                        manager.adapters["web_browser"],
                        "_windows_browser_candidates",
                        return_value=[],
                    ):
                        with patch("ecosystem.domains.desktop_control.browser_tool_adapter.Path.exists", return_value=True):
                            with patch("ecosystem.domains.desktop_control.browser_tool_adapter.subprocess.Popen", return_value=launched_process) as popen:
                                with patch("ecosystem.domains.desktop_control.browser_tool_adapter.os.startfile") as startfile:
                                    with patch("ecosystem.domains.desktop_control.browser_tool_adapter.webbrowser.open") as web_open:
                                        result = manager.execute(
                                            ToolActionRequest(
                                                adapter_name="web_browser",
                                                action="open_url",
                                                target="https://www.youtube.com",
                                                policy_approved=True,
                                            )
                                        )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["launcher"], "windows_shell")
            startfile.assert_called_once_with("https://www.youtube.com")
            popen.assert_not_called()
            web_open.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_open_url_falls_back_to_browser_debug_after_shell_and_browser_launchers(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(
                manager.adapters["web_browser"].debug_bridge,
                "open_url",
                return_value={
                    "opened": True,
                    "launcher": "browser_debug",
                    "pid": 9988,
                    "command": ["browser.exe", "--remote-debugging-port=9222"],
                    "evidence": {
                        "url": "https://www.youtube.com",
                        "browser": "coccoc",
                        "port": 9222,
                    },
                },
            ) as open_url:
                with patch.object(
                    manager.adapters["web_browser"],
                    "_windows_browser_candidates",
                    return_value=[],
                ) as candidates:
                    with patch("ecosystem.domains.desktop_control.browser_tool_adapter.os.name", "nt"):
                        with patch(
                            "ecosystem.domains.desktop_control.browser_tool_adapter.os.startfile",
                            side_effect=OSError("shell failed"),
                        ) as startfile:
                            with patch(
                                "ecosystem.domains.desktop_control.browser_tool_adapter.webbrowser.open",
                                return_value=False,
                            ) as web_open:
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="web_browser",
                                        action="open_url",
                                        target="https://www.youtube.com",
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["launcher"], "browser_debug")
            self.assertEqual(result["output"]["evidence"]["pid"], 9988)
            self.assertEqual(result["output"]["evidence"]["browser"], "coccoc")
            open_url.assert_called_once()
            candidates.assert_called_once()
            startfile.assert_called_once_with("https://www.youtube.com")
            web_open.assert_called_once_with("https://www.youtube.com", new=1, autoraise=True)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_open_url_prefers_browser_extension_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(
                manager.adapters["web_browser"].extension_bridge,
                "open_url",
                return_value={
                    "opened": True,
                    "launcher": "browser_extension",
                    "evidence": {
                        "url": "https://www.youtube.com",
                        "session_id": "tab-1",
                        "command_id": "extcmd-1",
                        "via": "browser_extension",
                    },
                },
            ) as open_url:
                with patch.object(manager.adapters["web_browser"].debug_bridge, "open_url") as debug_open:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="web_browser",
                            action="open_url",
                            target="https://www.youtube.com",
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["launcher"], "browser_extension")
            self.assertEqual(result["output"]["evidence"]["session_id"], "tab-1")
            open_url.assert_called_once()
            debug_open.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_invalid_confirmation_token_fails(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            result = manager.execute(
                ToolActionRequest(
                    adapter_name="web_browser",
                    action="fetch",
                    confirmed=True,
                    confirmation_token="confirm-missing",
                )
            )

            self.assertEqual(result["status"], "failed")
            self.assertIn("Confirmation token not found", result["detail"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_list_windows_confirmation_flow_uses_runtime(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch(
                "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                return_value=[{"Id": 101, "ProcessName": "Code", "MainWindowTitle": "Visual Studio Code"}],
            ):
                pending = manager.execute(
                    ToolActionRequest(adapter_name="gui", action="list_windows")
                )
                executed = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="list_windows",
                        confirmation_token=pending["confirmation_token"],
                        confirmed=True,
                    )
                )

            self.assertEqual(pending["status"], "awaiting_confirmation")
            self.assertEqual(executed["status"], "completed")
            self.assertEqual(executed["output"]["evidence"]["window_count"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_send_keys_pending_confirmation_persists_window_identity(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(
                manager.adapters["gui"],
                "_enumerate_windows",
                return_value=[
                    {
                        "id": 12,
                        "process_id": 456,
                        "window_handle": "ABCD",
                        "process_name": "msedge",
                        "window_title": "Facebook",
                    }
                ],
            ):
                pending = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="send_keys",
                        target="Facebook",
                        parameters={"keys": "hello"},
                    )
                )

            self.assertEqual(pending["status"], "awaiting_confirmation")
            items = manager.pending_confirmations()["items"]
            self.assertEqual(len(items), 1)
            stored_params = items[0]["request"]["parameters"]
            self.assertEqual(stored_params["expected_process_id"], 456)
            self.assertEqual(stored_params["expected_window_handle"], "ABCD")
            self.assertEqual(stored_params["window_title"], "Facebook")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_send_keys_confirmation_blocks_when_window_identity_changes(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            gui = manager.adapters["gui"]

            with patch.object(
                gui,
                "_enumerate_windows",
                side_effect=[
                    [
                        {
                            "id": 12,
                            "process_id": 456,
                            "window_handle": "ABCD",
                            "process_name": "msedge",
                            "window_title": "Facebook",
                        }
                    ],
                    [
                        {
                            "id": 13,
                            "process_id": 999,
                            "window_handle": "WXYZ",
                            "process_name": "msedge",
                            "window_title": "Facebook",
                        }
                    ],
                ],
            ):
                pending = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="send_keys",
                        target="Facebook",
                        parameters={"keys": "hello"},
                    )
                )
                with patch.object(gui, "_run_powershell_json") as run_ps:
                    confirmed = manager.execute(
                        ToolActionRequest(
                            adapter_name="gui",
                            action="send_keys",
                            target="Facebook",
                            confirmation_token=pending["confirmation_token"],
                            confirmed=True,
                        )
                    )

            self.assertEqual(confirmed["status"], "blocked")
            self.assertEqual(confirmed["failure_category"], "verification_failed")
            self.assertIn("identity changed", confirmed["detail"])
            self.assertTrue(confirmed["output"]["evidence"]["identity_mismatch"])
            self.assertEqual(
                confirmed["output"]["evidence"]["safety_event"],
                "desktop_confirmation_expired",
            )
            self.assertEqual(confirmed["output"]["evidence"]["preview_process_id"], 456)
            self.assertEqual(confirmed["output"]["evidence"]["execution_process_id"], 999)
            audit_dir = state_dir / "action_audit" / "desktop"
            audit_files = list(audit_dir.glob("*.json"))
            self.assertEqual(len(audit_files), 1)
            audit_payload = json.loads(audit_files[0].read_text(encoding="utf-8"))
            self.assertTrue(audit_payload["payload"]["identity_mismatch"])
            self.assertEqual(audit_payload["payload"]["safety_event"], "desktop_confirmation_expired")
            self.assertEqual(audit_payload["payload"]["mismatch_field"], "process_id")
            run_ps.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_pending_confirmation_persists_window_identity(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                return_value={
                    "status": "completed",
                    "detail": "windows",
                    "evidence": {
                        "window_count": 1,
                        "items": [
                            {
                                "id": 12,
                                "process_id": 456,
                                "window_handle": "ABCD",
                                "process_name": "msedge",
                                "window_title": "Facebook",
                            }
                        ],
                    },
                },
            ):
                pending = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="click_text",
                        target="Create new account",
                        parameters={"window_title_hint": "Facebook"},
                    )
                )

            self.assertEqual(pending["status"], "awaiting_confirmation")
            items = manager.pending_confirmations()["items"]
            self.assertEqual(len(items), 1)
            stored_params = items[0]["request"]["parameters"]
            self.assertEqual(stored_params["expected_process_id"], 456)
            self.assertEqual(stored_params["expected_window_handle"], "ABCD")
            self.assertEqual(stored_params["window_title_hint"], "Facebook")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_launch_and_terminate_process_confirmation_flow_uses_runtime(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            launched_process = unittest.mock.Mock()
            launched_process.pid = 43210
            launched_process.poll.return_value = None
            launched_process.returncode = 0

            with patch("ecosystem.domains.desktop_control.gui_tool_adapter.subprocess.Popen", return_value=launched_process):
                pending_launch = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="launch_process",
                        target="python",
                        parameters={"args": ["fixture.py"]},
                    )
                )
                executed_launch = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="launch_process",
                        target="python",
                        parameters={"args": ["fixture.py"]},
                        confirmation_token=pending_launch["confirmation_token"],
                        confirmed=True,
                    )
                )

            pending_terminate = manager.execute(
                ToolActionRequest(
                    adapter_name="gui",
                    action="terminate_process",
                    target=str(launched_process.pid),
                    parameters={"pid": launched_process.pid},
                )
            )
            executed_terminate = manager.execute(
                ToolActionRequest(
                    adapter_name="gui",
                    action="terminate_process",
                    target=str(launched_process.pid),
                    parameters={"pid": launched_process.pid},
                    confirmation_token=pending_terminate["confirmation_token"],
                    confirmed=True,
                )
            )

            self.assertEqual(pending_launch["status"], "awaiting_confirmation")
            self.assertEqual(executed_launch["status"], "completed")
            self.assertEqual(executed_launch["output"]["evidence"]["pid"], launched_process.pid)
            self.assertEqual(pending_terminate["status"], "awaiting_confirmation")
            self.assertEqual(executed_terminate["status"], "completed")
            self.assertTrue(executed_terminate["output"]["evidence"]["terminated"])
            launched_process.terminate.assert_called_once()
            launched_process.wait.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_capture_screen_dry_run_previews_output_path(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            preview = manager.execute(
                ToolActionRequest(adapter_name="gui", action="capture_screen", dry_run=True)
            )

            self.assertEqual(preview["status"], "preview")
            self.assertTrue(str(preview["preview"]["output_path"]).endswith(".png"))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_open_path_confirmation_flow_uses_runtime(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            fixture = outputs_dir / "open_me.txt"
            fixture.write_text("desktop control", encoding="utf-8")

            with patch("ecosystem.domains.desktop_control.gui_tool_adapter.os.startfile") as startfile:
                pending = manager.execute(
                    ToolActionRequest(adapter_name="gui", action="open_path", target=str(fixture))
                )
                executed = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="open_path",
                        target=str(fixture),
                        confirmation_token=pending["confirmation_token"],
                        confirmed=True,
                    )
                )

            self.assertEqual(pending["status"], "awaiting_confirmation")
            self.assertEqual(executed["status"], "completed")
            self.assertEqual(executed["output"]["evidence"]["path"], str(fixture))
            self.assertEqual(executed["output"]["evidence"]["path_kind"], "file")
            startfile.assert_called_once_with(str(fixture))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_adapter_delegates_to_broker_when_available(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            gui_adapter = manager.adapters["gui"]

            with patch.object(gui_adapter.broker_client, "is_available", return_value=True):
                with patch.object(
                    gui_adapter.broker_client,
                    "submit",
                    return_value={
                        "status": "completed",
                        "detail": "broker ok",
                        "evidence": {"window_count": 1},
                    },
                ) as submit:
                    pending = manager.execute(ToolActionRequest(adapter_name="gui", action="list_windows"))
                    executed = manager.execute(
                        ToolActionRequest(
                            adapter_name="gui",
                            action="list_windows",
                            confirmation_token=pending["confirmation_token"],
                            confirmed=True,
                        )
                    )

            self.assertEqual(executed["status"], "completed")
            self.assertEqual(executed["output"]["evidence"]["window_count"], 1)
            submit.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_activate_window_and_click_point_use_runtime(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch(
                "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                side_effect=[
                    {
                        "window_title": "Example Domain",
                        "activated": True,
                        "active_window_title": "Example Domain",
                        "active_window_handle": "1A2B",
                        "active_process_id": 4321,
                        "target_matched": True,
                    },
                    {
                        "x": 120,
                        "y": 340,
                        "clicked": True,
                        "active_window_title": "Example Domain",
                        "active_window_handle": "1A2B",
                        "active_process_id": 4321,
                        "expected_window_title": "",
                        "expected_window_handle": "",
                        "expected_process_id": 0,
                        "target_matched": True,
                    },
                ],
            ):
                activate = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="activate_window",
                        target="Example Domain",
                        policy_approved=True,
                    )
                )
                click = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="click_point",
                        parameters={"x": 120, "y": 340},
                        policy_approved=True,
                    )
                )

            self.assertEqual(activate["status"], "completed")
            self.assertTrue(activate["output"]["evidence"]["activated"])
            self.assertEqual(activate["output"]["evidence"]["active_window_handle"], "1A2B")
            self.assertEqual(click["status"], "completed")
            self.assertEqual(click["output"]["evidence"]["x"], 120)
            self.assertEqual(click["output"]["evidence"]["y"], 340)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_send_keys_blocks_when_foreground_window_mismatches(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(manager.adapters["gui"], "prefer_broker", False):
                with patch(
                    "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                    return_value={
                        "window_title": "Facebook",
                        "keys": "hello",
                        "activated": True,
                        "used_active_window_fallback": False,
                        "active_window_title": "Telegram",
                        "active_window_handle": "DEAD",
                        "active_process_id": 777,
                        "expected_window_handle": "BEEF",
                        "expected_process_id": 888,
                        "target_matched": False,
                    },
                ):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="gui",
                            action="send_keys",
                            target="Facebook",
                            parameters={"keys": "hello", "require_target_match": True},
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("active window did not match", result["detail"])
            self.assertEqual(result["failure_category"], "verification_failed")
            self.assertEqual(result["output"]["evidence"]["safety_event"], "foreground_window_mismatch")
            self.assertEqual(result["output"]["evidence"]["active_window_title"], "Telegram")
            self.assertEqual(result["output"]["evidence"]["expected_window_handle"], "BEEF")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_click_point_blocks_when_foreground_window_mismatches(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch.object(manager.adapters["gui"], "prefer_broker", False):
                with patch(
                    "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                    return_value={
                        "x": 120,
                        "y": 340,
                        "clicked": False,
                        "active_window_title": "Telegram",
                        "active_window_handle": "DEAD",
                        "active_process_id": 777,
                        "expected_window_title": "Facebook",
                        "expected_window_handle": "BEEF",
                        "expected_process_id": 888,
                        "target_matched": False,
                    },
                ):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="gui",
                            action="click_point",
                            parameters={
                                "x": 120,
                                "y": 340,
                                "expected_window_title": "Facebook",
                                "expected_window_handle": "BEEF",
                                "expected_process_id": 888,
                                "require_target_match": True,
                            },
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("active window did not match", result["detail"])
            self.assertEqual(result["failure_category"], "verification_failed")
            self.assertEqual(result["output"]["evidence"]["safety_event"], "foreground_window_mismatch")
            self.assertEqual(result["output"]["evidence"]["active_window_title"], "Telegram")
            self.assertEqual(result["output"]["evidence"]["expected_process_id"], 888)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_send_keys_refocuses_once_before_succeeding(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            gui = manager.adapters["gui"]

            with patch.object(
                gui,
                "_activate_window",
                return_value={
                    "status": "completed",
                    "detail": "GUI window activated.",
                    "evidence": {"target_matched": True},
                },
            ) as refocus:
                with patch(
                    "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                    side_effect=[
                        {
                            "window_title": "Facebook",
                            "keys": "hello",
                            "activated": True,
                            "used_active_window_fallback": False,
                            "active_window_title": "Telegram",
                            "active_window_handle": "DEAD",
                            "active_process_id": 777,
                            "expected_window_handle": "BEEF",
                            "expected_process_id": 888,
                            "target_matched": False,
                        },
                        {
                            "window_title": "Facebook",
                            "keys": "hello",
                            "activated": True,
                            "used_active_window_fallback": False,
                            "active_window_title": "Facebook",
                            "active_window_handle": "BEEF",
                            "active_process_id": 888,
                            "expected_window_handle": "BEEF",
                            "expected_process_id": 888,
                            "target_matched": True,
                        },
                    ],
                ):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="gui",
                            action="send_keys",
                            target="Facebook",
                            parameters={"keys": "hello", "require_target_match": True},
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertIn("after refocusing", result["detail"])
            self.assertTrue(result["output"]["evidence"]["refocus_attempted"])
            self.assertEqual(result["output"]["evidence"]["active_window_title"], "Facebook")
            refocus.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_click_point_refocuses_once_before_succeeding(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            gui = manager.adapters["gui"]

            with patch.object(
                gui,
                "_activate_window",
                return_value={
                    "status": "completed",
                    "detail": "GUI window activated.",
                    "evidence": {"target_matched": True},
                },
            ) as refocus:
                with patch(
                    "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                    side_effect=[
                        {
                            "x": 120,
                            "y": 340,
                            "clicked": False,
                            "active_window_title": "Telegram",
                            "active_window_handle": "DEAD",
                            "active_process_id": 777,
                            "expected_window_title": "Facebook",
                            "expected_window_handle": "BEEF",
                            "expected_process_id": 888,
                            "target_matched": False,
                        },
                        {
                            "x": 120,
                            "y": 340,
                            "clicked": True,
                            "active_window_title": "Facebook",
                            "active_window_handle": "BEEF",
                            "active_process_id": 888,
                            "expected_window_title": "Facebook",
                            "expected_window_handle": "BEEF",
                            "expected_process_id": 888,
                            "target_matched": True,
                        },
                    ],
                ):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="gui",
                            action="click_point",
                            parameters={
                                "x": 120,
                                "y": 340,
                                "expected_window_title": "Facebook",
                                "expected_window_handle": "BEEF",
                                "expected_process_id": 888,
                                "require_target_match": True,
                            },
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertIn("after refocusing", result["detail"])
            self.assertTrue(result["output"]["evidence"]["refocus_attempted"])
            self.assertEqual(result["output"]["evidence"]["active_window_title"], "Facebook")
            refocus.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_ocr_image_uses_runtime(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            image_path = outputs_dir / "capture.png"
            image_path.write_bytes(b"fake")
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            with patch(
                "ecosystem.domains.desktop_control.gui_tool_adapter.GuiToolAdapter._run_powershell_json",
                return_value={"text": "Example Domain", "line_count": 1},
            ):
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="ocr_image",
                        parameters={"image_path": str(image_path)},
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["text"], "Example Domain")
            self.assertEqual(result["output"]["evidence"]["engine"], "windows_ocr")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_observe_page_uses_browser_and_vision(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "observe_page", return_value=None):
                with patch.object(
                    browser_session.browser_adapter,
                    "execute",
                    return_value={"status": "completed", "detail": "opened", "evidence": {"url": "https://example.com"}},
                ) as open_page:
                    with patch.object(
                        browser_session.gui_adapter,
                        "execute",
                        side_effect=[
                            {
                                "status": "completed",
                                "detail": "windows",
                                "evidence": {
                                    "window_count": 1,
                                    "items": [{"process_name": "msedge", "window_title": "Example Domain", "id": 1}],
                                },
                            },
                            {
                                "status": "completed",
                                "detail": "activated",
                                "evidence": {"window_title": "Example Domain", "activated": True},
                            },
                            {
                                "status": "completed",
                                "detail": "captured",
                                "evidence": {"screenshot_path": str(outputs_dir / "capture.png")},
                            },
                        ],
                    ) as gui_execute:
                        with patch.object(
                            browser_session.inspector,
                            "describe_screen",
                            return_value={
                                "supported": True,
                                "visible": True,
                                "confidence": 0.91,
                                "summary": "Trang Example Domain dang hien thi.",
                                "visible_text": "Example Domain. This domain is for use in illustrative examples.",
                                "key_points": ["Example Domain"],
                                "page_hint": "Example Domain",
                                "model": "vision-model",
                            },
                        ) as describe:
                            with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="browser_session",
                                        action="observe_page",
                                        target="https://example.com",
                                        parameters={"window_title_hint": "Example"},
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["summary"], "Trang Example Domain dang hien thi.")
            self.assertEqual(result["output"]["evidence"]["window_title"], "Example Domain")
            open_page.assert_called_once()
            self.assertEqual(gui_execute.call_count, 3)
            describe.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_observe_page_prefers_browser_debug_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.debug_bridge,
                "observe_page",
                return_value={
                    "status": "completed",
                    "detail": "Browser CDP observation completed.",
                    "evidence": {
                        "summary": "Trang Example Domain dang hien thi.",
                        "visible_text": "Example Domain",
                        "window_title": "Example Domain",
                        "model": "browser_cdp",
                    },
                },
            ) as observe_page:
                with patch.object(browser_session.browser_adapter, "execute") as open_page:
                    with patch.object(browser_session.gui_adapter, "execute") as gui_execute:
                        result = manager.execute(
                            ToolActionRequest(
                                adapter_name="browser_session",
                                action="observe_page",
                                target="https://example.com",
                                parameters={"window_title_hint": "Example"},
                                policy_approved=True,
                            )
                        )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "browser_cdp")
            self.assertEqual(result["output"]["evidence"]["window_title"], "Example Domain")
            self.assertIn("sections", result["output"]["evidence"]["page_state"])
            observe_page.assert_called_once()
            open_page.assert_not_called()
            gui_execute.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_observe_page_uses_last_debug_page_for_current_browser_page(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.debug_bridge,
                "snapshot",
                return_value={
                    "status": "running",
                    "last_page_url": "file:///fixture",
                    "last_page_title": "Desktop Control Fixture",
                },
            ):
                with patch.object(browser_session.extension_bridge, "observe_page", return_value=None):
                    with patch.object(
                        browser_session.debug_bridge,
                        "observe_page",
                        return_value={
                            "status": "completed",
                            "detail": "Browser CDP observation completed.",
                            "evidence": {
                                "summary": "Trang Desktop Control Fixture dang hien thi.",
                                "visible_text": "Status: waiting for input.",
                                "window_title": "Desktop Control Fixture",
                                "observed_url": "file:///fixture",
                                "model": "browser_cdp",
                            },
                        },
                    ) as observe_page:
                        result = manager.execute(
                            ToolActionRequest(
                                adapter_name="browser_session",
                                action="observe_page",
                                parameters={"window_title_hint": ""},
                                policy_approved=True,
                            )
                        )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["observed_url"], "file:///fixture")
            observe_page.assert_called_once_with(
                target_url="file:///fixture",
                title_hint="Desktop Control Fixture",
                timeout_seconds=45,
            )
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_observe_page_prefers_browser_extension_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.extension_bridge,
                "observe_page",
                return_value={
                    "status": "completed",
                    "detail": "Browser extension observation completed.",
                    "evidence": {
                        "summary": "Trang Facebook dang hien thi.",
                        "visible_text": "Log in to Facebook",
                        "window_title": "Facebook",
                        "model": "browser_extension",
                    },
                },
            ) as observe_page:
                with patch.object(browser_session.debug_bridge, "observe_page") as debug_observe:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="observe_page",
                            target="https://www.facebook.com/",
                            parameters={"window_title_hint": "Facebook"},
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "browser_extension")
            self.assertIn("page_state", result["output"]["evidence"])
            self.assertEqual(result["output"]["evidence"]["page_state"].get("title"), "Facebook")
            self.assertIn("sections", result["output"]["evidence"]["page_state"])
            observe_page.assert_called_once()
            debug_observe.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_follow_link_opens_direct_url_and_observes_destination(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.browser_adapter,
                "execute",
                return_value={
                    "status": "completed",
                    "detail": "Browser open request issued via browser_debug.",
                    "evidence": {"url": "https://example.com/latest"},
                },
            ) as open_url:
                with patch.object(
                    browser_session,
                    "_observe_page",
                    return_value={
                        "status": "completed",
                        "detail": "Browser session observation completed.",
                        "evidence": {
                            "observed_url": "https://example.com/latest",
                            "window_title": "Latest Movies",
                            "page_state": {
                                "title": "Latest Movies",
                                "links": [{"label": "Trending now", "kind": "anchor"}],
                            },
                        },
                    },
                ) as observe_page:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="follow_link",
                            parameters={"url": "https://example.com/latest"},
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["observed_url"], "https://example.com/latest")
            self.assertEqual(result["output"]["evidence"]["follow_action"]["mode"], "direct_url")
            open_url.assert_called_once()
            observe_page.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_follow_link_clicks_label_and_observes_destination(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session,
                "_click_text",
                return_value={
                    "status": "completed",
                    "detail": "Clicked visible link.",
                    "evidence": {
                        "label": "Latest movies",
                        "post_action": {"observed": True, "ui_changed": True},
                        "verification": {"verified": True},
                    },
                },
            ) as click_text:
                with patch.object(
                    browser_session,
                    "_observe_page",
                    return_value={
                        "status": "completed",
                        "detail": "Browser session observation completed.",
                        "evidence": {
                            "observed_url": "https://movies.example/hot",
                            "window_title": "Hot Movies",
                            "page_state": {
                                "title": "Hot Movies",
                                "content_items": [{"label": "Movie A", "kind": "content"}],
                            },
                        },
                    },
                ) as observe_page:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="follow_link",
                            target="Latest movies",
                            parameters={"window_title_hint": "Movie Site"},
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["follow_action"]["mode"], "click_text")
            self.assertEqual(result["output"]["evidence"]["follow_action"]["label"], "Latest movies")
            click_preview = click_text.call_args.args[0]
            self.assertEqual(click_preview["semantic_target"]["target_role"], "link")
            observe_page.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_blocks_on_structured_locator_ambiguity(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]
            with patch.object(browser_session.extension_bridge, "click_text", return_value=None):
                with patch.object(browser_session.debug_bridge, "click_text", return_value=None):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="click_text",
                            target="Go",
                            parameters={
                                "semantic_target": {
                                    "target_role": "button",
                                    "name": "Submit",
                                    "testid": "a",
                                    "id": "b",
                                },
                            },
                            policy_approved=True,
                        )
                    )
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(
                str(result["output"]["evidence"].get("reason") or ""),
                "structured_locator_ambiguous",
            )
            self.assertEqual(result["output"]["evidence"]["recovery"]["action"], "requery_snapshot")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_uses_structured_playwright_selector_before_vision(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]
            with patch.object(browser_session.extension_bridge, "click_text", return_value=None):
                with patch.object(browser_session.debug_bridge, "click_text", return_value=None):
                    with patch(
                        "ecosystem.domains.desktop_control.browser_session_tool_adapter.playwright_available",
                        return_value=True,
                    ):
                        with patch(
                            "ecosystem.domains.desktop_control.browser_session_tool_adapter.analyze_structured_locator_ranking",
                            return_value={
                                "status": "ok",
                                "top": "testid:submit-btn",
                                "score": 3.5,
                                "kind": "testid",
                                "value": "submit-btn",
                                "selector": '[data-testid="submit-btn"]',
                            },
                        ):
                            with patch.object(
                                browser_session.playwright_adapter,
                                "click_locator",
                                return_value={
                                    "status": "completed",
                                    "detail": "clicked [data-testid=\"submit-btn\"]",
                                    "evidence": {
                                        "post_action": {"observed": True, "ui_changed": True},
                                    },
                                },
                            ) as click_locator:
                                with patch.object(browser_session.gui_adapter, "execute") as gui_execute:
                                    with patch.object(browser_session.inspector, "locate_click_target") as locate:
                                        result = manager.execute(
                                            ToolActionRequest(
                                                adapter_name="browser_session",
                                                action="click_text",
                                                target="Submit",
                                                parameters={
                                                    "semantic_target": {
                                                        "target_role": "button",
                                                        "testid": "submit-btn",
                                                    }
                                                },
                                                policy_approved=True,
                                            )
                                        )
            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "playwright")
            self.assertEqual(result["output"]["evidence"]["selector"], '[data-testid="submit-btn"]')
            self.assertEqual(result["output"]["evidence"]["execution_lane"], "playwright")
            click_locator.assert_called_once_with('[data-testid="submit-btn"]')
            gui_execute.assert_not_called()
            locate.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_observe_page_prefers_gui_broker_when_available(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "observe_page", return_value=None):
                with patch.object(
                    browser_session.browser_adapter,
                    "execute",
                    return_value={"status": "completed", "detail": "opened", "evidence": {"url": "https://example.com"}},
                ) as open_page:
                    with patch.object(browser_session.gui_adapter.broker_client, "is_available", return_value=True):
                        with patch.object(
                            browser_session.gui_adapter.broker_client,
                            "submit",
                            side_effect=[
                                {
                                    "status": "completed",
                                    "detail": "windows",
                                    "evidence": {
                                        "window_count": 1,
                                        "items": [{"process_name": "msedge", "window_title": "Example Domain", "id": 1}],
                                    },
                                },
                                {
                                    "status": "completed",
                                    "detail": "activated",
                                    "evidence": {"window_title": "Example Domain", "activated": True},
                                },
                                {
                                    "status": "completed",
                                    "detail": "captured",
                                    "evidence": {"screenshot_path": str(outputs_dir / "capture.png")},
                                },
                            ],
                        ) as submit:
                            with patch.object(
                                browser_session.inspector,
                                "describe_screen",
                                return_value={
                                    "supported": True,
                                    "visible": True,
                                    "confidence": 0.91,
                                    "summary": "Trang Example Domain dang hien thi.",
                                    "visible_text": "Example Domain. This domain is for use in illustrative examples.",
                                    "key_points": ["Example Domain"],
                                    "page_hint": "Example Domain",
                                    "model": "vision-model",
                                },
                            ):
                                with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                    result = manager.execute(
                                        ToolActionRequest(
                                            adapter_name="browser_session",
                                            action="observe_page",
                                            target="https://example.com",
                                            parameters={"window_title_hint": "Example"},
                                            policy_approved=True,
                                        )
                                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["window_count"], 1)
            self.assertEqual(submit.call_count, 3)
            open_page.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_locates_and_clicks_point(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "click_text", return_value=None):
                with patch.object(
                    browser_session.gui_adapter,
                    "execute",
                    side_effect=[
                        {
                            "status": "completed",
                            "detail": "windows",
                            "evidence": {
                                "window_count": 1,
                                "items": [
                                    {
                                        "process_name": "msedge",
                                        "window_title": "Facebook",
                                        "id": 1,
                                        "process_id": 321,
                                        "window_handle": "FACE",
                                    }
                                ],
                            },
                        },
                        {
                            "status": "completed",
                            "detail": "windows",
                            "evidence": {
                                "window_count": 1,
                                "items": [
                                    {
                                        "process_name": "msedge",
                                        "window_title": "Facebook",
                                        "id": 1,
                                        "process_id": 321,
                                        "window_handle": "FACE",
                                    }
                                ],
                            },
                        },
                        {
                            "status": "completed",
                            "detail": "activated",
                            "evidence": {"window_title": "Facebook", "activated": True},
                        },
                        {
                            "status": "completed",
                            "detail": "captured",
                            "evidence": {"screenshot_path": str(outputs_dir / "facebook.png")},
                        },
                        {
                            "status": "completed",
                            "detail": "clicked",
                            "evidence": {"x": 420, "y": 210, "clicked": True},
                        },
                    ],
                ) as gui_execute:
                    with patch.object(
                        browser_session.inspector,
                        "locate_click_target",
                        return_value={
                            "supported": True,
                            "found": True,
                            "confidence": 0.87,
                            "x": 420,
                            "y": 210,
                            "reason": "Matched visible button label.",
                            "model": "vision-model",
                        },
                    ) as locate:
                        with patch.object(
                            browser_session,
                            "_observe_post_action",
                            return_value={
                                "observed": True,
                                "ui_changed": True,
                                "summary": "Modal dang ky dang mo.",
                                "visible_text": "Create new account",
                                "model": "vision-model",
                            },
                        ) as observe_post_action:
                            with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="browser_session",
                                        action="click_text",
                                        target="Dang nhap",
                                        parameters={"window_title_hint": "Facebook"},
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["x"], 420)
            self.assertEqual(result["output"]["evidence"]["y"], 210)
            self.assertEqual(result["output"]["evidence"]["label"], "Dang nhap")
            self.assertTrue(result["output"]["evidence"]["post_action"]["ui_changed"])
            self.assertTrue(result["output"]["evidence"]["verification"]["verified"])
            self.assertEqual(gui_execute.call_count, 5)
            click_request = gui_execute.call_args_list[4].args[0]
            self.assertEqual(click_request.parameters["expected_window_title"], "Facebook")
            self.assertEqual(click_request.parameters["expected_process_id"], 321)
            self.assertEqual(click_request.parameters["expected_window_handle"], "FACE")
            self.assertTrue(click_request.parameters["require_target_match"])
            locate.assert_called_once()
            observe_post_action.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_blocks_when_post_action_verification_fails(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "click_text", return_value=None):
                with patch.object(
                    browser_session.gui_adapter,
                    "execute",
                    side_effect=[
                        {
                            "status": "completed",
                            "detail": "windows",
                            "evidence": {
                                "window_count": 1,
                                "items": [
                                    {
                                        "process_name": "msedge",
                                        "window_title": "Facebook",
                                        "id": 1,
                                        "process_id": 321,
                                        "window_handle": "FACE",
                                    }
                                ],
                            },
                        },
                        {
                            "status": "completed",
                            "detail": "windows",
                            "evidence": {
                                "window_count": 1,
                                "items": [
                                    {
                                        "process_name": "msedge",
                                        "window_title": "Facebook",
                                        "id": 1,
                                        "process_id": 321,
                                        "window_handle": "FACE",
                                    }
                                ],
                            },
                        },
                        {
                            "status": "completed",
                            "detail": "activated",
                            "evidence": {"window_title": "Facebook", "activated": True},
                        },
                        {
                            "status": "completed",
                            "detail": "captured",
                            "evidence": {"screenshot_path": str(outputs_dir / "facebook.png")},
                        },
                        {
                            "status": "completed",
                            "detail": "clicked",
                            "evidence": {"x": 420, "y": 210, "clicked": True},
                        },
                    ],
                ):
                    with patch.object(
                        browser_session.inspector,
                        "locate_click_target",
                        return_value={
                            "supported": True,
                            "found": True,
                            "confidence": 0.87,
                            "x": 420,
                            "y": 210,
                            "reason": "Matched visible button label.",
                            "model": "vision-model",
                        },
                    ):
                        with patch.object(
                            browser_session,
                            "_observe_post_action",
                            side_effect=[
                                {
                                    "observed": False,
                                    "ui_changed": False,
                                    "summary": "",
                                    "visible_text": "",
                                    "model": "vision-model",
                                },
                                {
                                    "observed": False,
                                    "ui_changed": False,
                                    "summary": "",
                                    "visible_text": "",
                                    "model": "vision-model",
                                },
                            ],
                        ) as observe_post_action:
                            with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="browser_session",
                                        action="click_text",
                                        target="Dang nhap",
                                        parameters={"window_title_hint": "Facebook"},
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["failure_category"], "verification_failed")
            evidence = result["output"]["evidence"]
            self.assertFalse(evidence["verification"]["verified"])
            self.assertEqual(evidence["verification"]["stage"], "verify")
            self.assertEqual(evidence["recovery"]["action"], "requery_snapshot")
            self.assertEqual(evidence["browser_agent"]["failure_report"]["stage"], "verify")
            self.assertEqual(len(evidence["recovery_attempts"]), 1)
            self.assertEqual(observe_post_action.call_count, 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_recovers_after_verify_requery_snapshot(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "click_text", return_value=None):
                with patch.object(
                    browser_session.gui_adapter,
                    "execute",
                    side_effect=[
                        {
                            "status": "completed",
                            "detail": "windows",
                            "evidence": {
                                "window_count": 1,
                                "items": [
                                    {
                                        "process_name": "msedge",
                                        "window_title": "Facebook",
                                        "id": 1,
                                        "process_id": 321,
                                        "window_handle": "FACE",
                                    }
                                ],
                            },
                        },
                        {
                            "status": "completed",
                            "detail": "windows",
                            "evidence": {
                                "window_count": 1,
                                "items": [
                                    {
                                        "process_name": "msedge",
                                        "window_title": "Facebook",
                                        "id": 1,
                                        "process_id": 321,
                                        "window_handle": "FACE",
                                    }
                                ],
                            },
                        },
                        {
                            "status": "completed",
                            "detail": "activated",
                            "evidence": {"window_title": "Facebook", "activated": True},
                        },
                        {
                            "status": "completed",
                            "detail": "captured",
                            "evidence": {"screenshot_path": str(outputs_dir / "facebook.png")},
                        },
                        {
                            "status": "completed",
                            "detail": "clicked",
                            "evidence": {"x": 420, "y": 210, "clicked": True},
                        },
                    ],
                ):
                    with patch.object(
                        browser_session.inspector,
                        "locate_click_target",
                        return_value={
                            "supported": True,
                            "found": True,
                            "confidence": 0.87,
                            "x": 420,
                            "y": 210,
                            "reason": "Matched visible button label.",
                            "model": "vision-model",
                        },
                    ):
                        with patch.object(
                            browser_session,
                            "_observe_post_action",
                            side_effect=[
                                {
                                    "observed": False,
                                    "ui_changed": False,
                                    "summary": "",
                                    "visible_text": "",
                                    "model": "vision-model",
                                },
                                {
                                    "observed": True,
                                    "ui_changed": True,
                                    "summary": "Dialog opened.",
                                    "visible_text": "Create new account",
                                    "model": "vision-model",
                                },
                            ],
                        ) as observe_post_action:
                            with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="browser_session",
                                        action="click_text",
                                        target="Dang nhap",
                                        parameters={"window_title_hint": "Facebook"},
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "completed")
            evidence = result["output"]["evidence"]
            self.assertTrue(evidence["verification"]["verified"])
            self.assertTrue(evidence["verification"]["recovered"])
            self.assertEqual(len(evidence["recovery_attempts"]), 1)
            self.assertEqual(evidence["recovery_attempts"][0]["action"], "requery_snapshot")
            self.assertEqual(observe_post_action.call_count, 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_prefers_browser_debug_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.debug_bridge,
                "click_text",
                return_value={
                    "status": "completed",
                    "detail": "Browser CDP click completed.",
                    "evidence": {
                        "label": "Create new account",
                        "tag": "button",
                        "matched_text": "Create new account",
                        "post_action": {"observed": True, "ui_changed": True},
                        "via": "browser_cdp",
                        "model": "browser_cdp",
                    },
                },
            ) as click_text:
                with patch.object(browser_session.gui_adapter, "execute") as gui_execute:
                    with patch.object(browser_session.inspector, "locate_click_target") as locate:
                        result = manager.execute(
                            ToolActionRequest(
                                adapter_name="browser_session",
                                action="click_text",
                                target="Create new account",
                                parameters={
                                    "navigation_target": "https://www.facebook.com/",
                                    "window_title_hint": "Facebook",
                                },
                                policy_approved=True,
                            )
                        )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "browser_cdp")
            self.assertEqual(result["output"]["evidence"]["tag"], "button")
            click_text.assert_called_once()
            gui_execute.assert_not_called()
            locate.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_prefers_browser_extension_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.extension_bridge,
                "click_text",
                return_value={
                    "status": "completed",
                    "detail": "Browser extension click completed.",
                    "evidence": {
                        "label": "Create new account",
                        "matched_text": "Create new account",
                        "post_action": {"observed": True, "ui_changed": True},
                        "via": "browser_extension",
                        "model": "browser_extension",
                    },
                },
            ) as click_text:
                with patch.object(browser_session.debug_bridge, "click_text") as debug_click:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="click_text",
                            target="Create new account",
                            parameters={
                                "navigation_target": "https://www.facebook.com/",
                                "window_title_hint": "Facebook",
                            },
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "browser_extension")
            click_text.assert_called_once()
            debug_click.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_field_locates_clicks_and_types(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "fill_field", return_value=None):
                with patch.object(
                    browser_session.browser_adapter,
                    "execute",
                    return_value={
                        "status": "completed",
                        "detail": "opened",
                        "evidence": {"url": "https://www.facebook.com/"},
                    },
                ) as open_page:
                    with patch.object(
                        browser_session.gui_adapter,
                        "execute",
                        side_effect=[
                            {
                                "status": "completed",
                                "detail": "windows",
                                "evidence": {
                                    "window_count": 1,
                                    "items": [{"process_name": "msedge", "window_title": "Facebook", "id": 1}],
                                },
                            },
                            {
                                "status": "completed",
                                "detail": "activated",
                                "evidence": {"window_title": "Facebook", "activated": True},
                            },
                            {
                                "status": "completed",
                                "detail": "GUI key sequence sent.",
                                "evidence": {"window_title": "Facebook", "keys": "^lhttps://www.facebook.com/{ENTER}"},
                            },
                            {
                                "status": "completed",
                                "detail": "windows",
                                "evidence": {
                                    "window_count": 1,
                                    "items": [{"process_name": "msedge", "window_title": "Facebook", "id": 1}],
                                },
                            },
                            {
                                "status": "completed",
                                "detail": "activated",
                                "evidence": {"window_title": "Facebook", "activated": True},
                            },
                            {
                                "status": "completed",
                                "detail": "captured",
                                "evidence": {"screenshot_path": str(outputs_dir / "facebook.png")},
                            },
                            {
                                "status": "completed",
                                "detail": "clicked",
                                "evidence": {"x": 320, "y": 260, "clicked": True},
                            },
                            {
                                "status": "completed",
                                "detail": "GUI key sequence sent.",
                                "evidence": {"window_title": "Facebook", "keys": "^a{BACKSPACE}demo@example.com{ENTER}"},
                            },
                        ],
                    ) as gui_execute:
                        with patch.object(
                            browser_session.inspector,
                            "locate_click_target",
                            return_value={
                                "supported": True,
                                "found": True,
                                "confidence": 0.91,
                                "x": 320,
                                "y": 260,
                                "reason": "Matched email field.",
                                "model": "vision-model",
                            },
                        ) as locate:
                            with patch.object(
                                browser_session,
                                "_observe_post_action",
                                return_value={
                                    "observed": True,
                                    "ui_changed": True,
                                    "summary": "O email da duoc dien.",
                                    "visible_text": "demo@example.com",
                                    "model": "vision-model",
                                },
                            ) as observe_post_action:
                                with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                    result = manager.execute(
                                        ToolActionRequest(
                                            adapter_name="browser_session",
                                            action="fill_field",
                                            target="Email",
                                            parameters={
                                                "value": "demo@example.com",
                                                "navigation_target": "https://www.facebook.com/",
                                                "window_title_hint": "Facebook",
                                                "submit": True,
                                            },
                                            policy_approved=True,
                                        )
                                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["label"], "Email")
            self.assertEqual(result["output"]["evidence"]["value"], "demo@example.com")
            self.assertTrue(result["output"]["evidence"]["submitted"])
            self.assertEqual(result["output"]["evidence"]["keys"], "^a{BACKSPACE}demo@example.com{ENTER}")
            self.assertTrue(result["output"]["evidence"]["post_action"]["ui_changed"])
            self.assertTrue(result["output"]["evidence"]["verification"]["verified"])
            self.assertEqual(gui_execute.call_count, 8)
            locate.assert_called_once()
            observe_post_action.assert_called_once()
            open_page.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_field_prefers_browser_debug_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.debug_bridge,
                "fill_field",
                return_value={
                    "status": "completed",
                    "detail": "Browser CDP fill completed.",
                    "evidence": {
                        "label": "Email",
                        "value": "demo@example.com",
                        "submitted": True,
                        "tag": "input",
                        "field_type": "text",
                        "post_action": {"observed": True, "ui_changed": True},
                        "via": "browser_cdp",
                        "model": "browser_cdp",
                    },
                },
            ) as fill_field:
                with patch.object(browser_session.gui_adapter, "execute") as gui_execute:
                    with patch.object(browser_session.inspector, "locate_click_target") as locate:
                        result = manager.execute(
                            ToolActionRequest(
                                adapter_name="browser_session",
                                action="fill_field",
                                target="Email",
                                parameters={
                                    "value": "demo@example.com",
                                    "navigation_target": "https://www.facebook.com/",
                                    "window_title_hint": "Facebook",
                                    "submit": True,
                                },
                                policy_approved=True,
                            )
                        )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "browser_cdp")
            self.assertEqual(result["output"]["evidence"]["tag"], "input")
            self.assertTrue(result["output"]["evidence"]["submitted"])
            fill_field.assert_called_once()
            gui_execute.assert_not_called()
            locate.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_field_prefers_browser_extension_bridge(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.extension_bridge,
                "fill_field",
                return_value={
                    "status": "completed",
                    "detail": "Browser extension fill completed.",
                    "evidence": {
                        "label": "Email",
                        "value": "demo@example.com",
                        "submitted": True,
                        "post_action": {"observed": True, "ui_changed": True},
                        "via": "browser_extension",
                        "model": "browser_extension",
                    },
                },
            ) as fill_field:
                with patch.object(browser_session.debug_bridge, "fill_field") as debug_fill:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="fill_field",
                            target="Email",
                            parameters={
                                "value": "demo@example.com",
                                "navigation_target": "https://www.facebook.com/",
                                "window_title_hint": "Facebook",
                                "submit": True,
                            },
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["model"], "browser_extension")
            fill_field.assert_called_once()
            debug_fill.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_field_blocks_extension_ambiguous_target(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.extension_bridge,
                "fill_field",
                return_value={
                    "status": "blocked",
                    "detail": "Browser extension fill blocked.",
                    "evidence": {
                        "label": "Email",
                        "reason": "ambiguous",
                        "alternatives": ["Work email", "Personal email"],
                        "safety_event": "ambiguous_target",
                    },
                    "failure_category": "verification_failed",
                },
            ) as fill_field:
                with patch.object(browser_session.debug_bridge, "fill_field") as debug_fill:
                    with patch.object(browser_session.gui_adapter, "execute") as gui_execute:
                        result = manager.execute(
                            ToolActionRequest(
                                adapter_name="browser_session",
                                action="fill_field",
                                target="Email",
                                parameters={
                                    "value": "demo@example.com",
                                    "navigation_target": "https://www.facebook.com/",
                                    "window_title_hint": "Facebook",
                                },
                                policy_approved=True,
                            )
                        )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["output"]["evidence"]["safety_event"], "ambiguous_target")
            self.assertEqual(result["output"]["evidence"]["reason"], "ambiguous")
            failure_report = result["output"]["evidence"]["browser_agent"]["failure_report"]
            self.assertEqual(failure_report["failure_category"], "ambiguous_target")
            self.assertEqual(failure_report["stage"], "resolve")
            fill_field.assert_called_once()
            debug_fill.assert_not_called()
            gui_execute.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_field_uses_structured_playwright_selector_before_vision(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]
            with patch.object(browser_session.extension_bridge, "fill_field", return_value=None):
                with patch.object(browser_session.debug_bridge, "fill_field", return_value=None):
                    with patch(
                        "ecosystem.domains.desktop_control.browser_session_tool_adapter.playwright_available",
                        return_value=True,
                    ):
                        with patch(
                            "ecosystem.domains.desktop_control.browser_session_tool_adapter.analyze_structured_locator_ranking",
                            return_value={
                                "status": "ok",
                                "top": "testid:email-input",
                                "score": 3.5,
                                "kind": "testid",
                                "value": "email-input",
                                "selector": '[data-testid="email-input"]',
                            },
                        ):
                            with patch.object(
                                browser_session.playwright_adapter,
                                "fill_locator",
                                return_value={
                                    "status": "completed",
                                    "detail": "filled [data-testid=\"email-input\"]",
                                    "evidence": {},
                                },
                            ) as fill_locator:
                                with patch.object(browser_session.gui_adapter, "execute") as gui_execute:
                                    with patch.object(browser_session.inspector, "locate_click_target") as locate:
                                        result = manager.execute(
                                            ToolActionRequest(
                                                adapter_name="browser_session",
                                                action="fill_field",
                                                target="Email",
                                                parameters={
                                                    "value": "demo@example.com",
                                                    "semantic_target": {
                                                        "target_role": "textbox",
                                                        "testid": "email-input",
                                                    },
                                                    "submit": True,
                                                },
                                                policy_approved=True,
                                            )
                                        )
            self.assertEqual(result["status"], "completed")
            evidence = result["output"]["evidence"]
            self.assertEqual(evidence["model"], "playwright")
            self.assertEqual(evidence["selector"], '[data-testid="email-input"]')
            self.assertEqual(evidence["value"], "demo@example.com")
            self.assertTrue(evidence["submitted"])
            self.assertEqual(evidence["execution_lane"], "playwright")
            fill_locator.assert_called_once_with('[data-testid="email-input"]', "demo@example.com")
            gui_execute.assert_not_called()
            locate.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_preview_stops_before_submit(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            result = manager.execute(
                ToolActionRequest(
                    adapter_name="browser_session",
                    action="fill_form",
                    parameters={
                        "window_title_hint": "Registration Fixture",
                        "submit_label": "Create account",
                        "fields": [
                            {"label": "Full name", "value": "Demo User", "required": True},
                            {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                            {"label": "Password", "value": "secret-pass", "type": "password", "required": True},
                        ],
                    },
                    dry_run=True,
                )
            )

            self.assertEqual(result["status"], "preview")
            self.assertTrue(result["preview"]["submission_pending"])
            password_preview = result["preview"]["fields"][2]
            self.assertEqual(password_preview["value"], "[redacted]")
            self.assertEqual(password_preview["value_length"], len("secret-pass"))
            self.assertEqual(manager.pending_confirmations()["count"], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_fills_required_fields_and_masks_password(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            def fake_fill(field_preview, *, timeout_seconds):
                return {
                    "status": "completed",
                    "detail": f"filled {field_preview['label']}",
                    "evidence": {
                        "label": field_preview["label"],
                        "value": field_preview["value"],
                        "keys": "^a{BACKSPACE}" + field_preview["value"],
                        "post_action": {"observed": True, "ui_changed": True},
                    },
                }

            with patch.object(browser_session, "_fill_field", side_effect=fake_fill) as fill_field:
                with patch.object(
                    browser_session.browser_adapter,
                    "execute",
                    return_value={
                        "status": "completed",
                        "detail": "Browser open request issued via browser_debug.",
                        "evidence": {"url": "file:///fixture"},
                    },
                ) as open_url:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="fill_form",
                            parameters={
                                "window_title_hint": "Registration Fixture",
                                "navigation_target": "file:///fixture",
                                "submit_label": "Create account",
                                "fields": [
                                    {"label": "Full name", "value": "Demo User", "required": True},
                                    {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                                    {"label": "Password", "value": "secret-pass", "type": "password", "required": True},
                                ],
                            },
                            policy_approved=True,
                        )
                    )

            evidence = result["output"]["evidence"]
            self.assertEqual(result["status"], "completed")
            open_url.assert_called_once()
            self.assertEqual(fill_field.call_count, 3)
            self.assertEqual(evidence["filled_field_count"], 3)
            self.assertTrue(evidence["submission_pending"])
            self.assertEqual(evidence["timeline"][0]["action"], "open_url")
            self.assertEqual(evidence["fields"][2]["value"], "[redacted]")
            self.assertEqual(evidence["timeline"][3]["evidence"]["value"], "[redacted]")
            self.assertEqual(evidence["timeline"][3]["evidence"]["keys"], "[redacted]")
            self.assertEqual(evidence["pending_action"]["kind"], "registration_submit_confirmation")
            self.assertEqual(evidence["pending_action"]["target"], "Create account")
            self.assertEqual(manager.pending_confirmations()["count"], 1)
            self.assertNotIn("secret-pass", json.dumps(result, ensure_ascii=False))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_submit_confirmation_clicks_once(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session,
                "_fill_field",
                return_value={
                    "status": "completed",
                    "detail": "filled",
                    "evidence": {
                        "process_id": 111,
                        "window_handle": "AAAA",
                        "window_title": "Registration Fixture",
                        "post_action": {"observed": True},
                    },
                },
            ):
                filled = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="fill_form",
                        parameters={
                            "window_title_hint": "Registration Fixture",
                            "submit_label": "Create account",
                            "fields": [
                                {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                                {"label": "Password", "value": "secret-pass", "type": "password", "required": True},
                            ],
                        },
                        policy_approved=True,
                    )
                )

            token = filled["output"]["evidence"]["pending_action"]["confirmation_token"]
            with patch.object(browser_session, "_browser_windows", return_value=[]):
                with patch.object(
                    browser_session,
                    "_click_text",
                    return_value={
                        "status": "completed",
                        "detail": "submit clicked",
                        "evidence": {"label": "Create account", "clicked": True},
                    },
                ) as click_text:
                    submitted = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="click_text",
                            confirmed=True,
                            confirmation_token=token,
                        )
                    )

            self.assertEqual(submitted["status"], "completed")
            self.assertEqual(submitted["target"], "Create account")
            self.assertEqual(click_text.call_count, 1)
            self.assertEqual(manager.pending_confirmations()["count"], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_submit_confirmation_blocks_identity_mismatch(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session,
                "_fill_field",
                return_value={
                    "status": "completed",
                    "detail": "filled",
                    "evidence": {
                        "process_id": 111,
                        "window_handle": "AAAA",
                        "window_title": "Registration Fixture",
                    },
                },
            ):
                filled = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="fill_form",
                        parameters={
                            "window_title_hint": "Registration Fixture",
                            "submit_label": "Create account",
                            "fields": [
                                {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                                {"label": "Password", "value": "secret-pass", "type": "password", "required": True},
                            ],
                        },
                        policy_approved=True,
                    )
                )

            token = filled["output"]["evidence"]["pending_action"]["confirmation_token"]
            with patch.object(
                browser_session,
                "_browser_windows",
                return_value=[
                    {
                        "id": 1,
                        "process_id": 222,
                        "window_handle": "BBBB",
                        "process_name": "msedge",
                        "window_title": "Registration Fixture",
                    }
                ],
            ):
                with patch.object(browser_session, "_click_text") as click_text:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="click_text",
                            confirmed=True,
                            confirmation_token=token,
                        )
                    )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["output"]["evidence"]["safety_event"], "desktop_confirmation_expired")
            self.assertEqual(result["output"]["evidence"]["mismatch_field"], "process_id")
            click_text.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_missing_required_field_blocks_before_action(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session, "_fill_field") as fill_field:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="fill_form",
                        parameters={
                            "fields": [
                                {"label": "Full name", "value": "Demo User", "required": True},
                                {"label": "Email", "value": "", "type": "email", "required": True},
                            ],
                        },
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("missing required field", result["detail"])
            fill_field.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_ambiguous_duplicate_field_blocks(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session, "_fill_field") as fill_field:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="fill_form",
                        parameters={
                            "fields": [
                                {"label": "Email", "value": "primary@example.com", "type": "email"},
                                {"label": "Email", "value": "backup@example.com", "type": "email"},
                            ],
                        },
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("ambiguous duplicate field", result["detail"])
            fill_field.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_terms_checkbox_requires_user_policy(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            result = manager.execute(
                ToolActionRequest(
                    adapter_name="browser_session",
                    action="fill_form",
                    parameters={
                        "fields": [
                            {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                            {"label": "I agree to the terms", "value": "true", "type": "terms_checkbox", "required": True},
                        ],
                    },
                    policy_approved=True,
                )
            )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("requires explicit user approval", result["detail"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_dropdown_selects_allowed_country(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session,
                "_fill_field",
                return_value={"status": "completed", "detail": "selected", "evidence": {"label": "Country", "value": "Vietnam"}},
            ) as fill_field:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="fill_form",
                        parameters={
                            "fields": [
                                {"label": "Country", "value": "Vietnam", "type": "select", "options": ["Vietnam", "Thailand"]},
                            ],
                        },
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["timeline"][0]["action"], "select_option")
            fill_field.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_dropdown_uses_playwright_selector_when_available(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch(
                "ecosystem.domains.desktop_control.browser_session_tool_adapter.playwright_available",
                return_value=True,
            ):
                with patch(
                    "ecosystem.domains.desktop_control.browser_session_tool_adapter.analyze_structured_locator_ranking",
                    return_value={
                        "status": "ok",
                        "top": "testid:country-select",
                        "score": 3.5,
                        "kind": "testid",
                        "value": "country-select",
                        "selector": '[data-testid="country-select"]',
                    },
                ):
                    with patch.object(
                        browser_session.playwright_adapter,
                        "select_locator",
                        return_value={
                            "status": "completed",
                            "detail": "selected Vietnam",
                            "evidence": {},
                        },
                    ) as select_locator:
                        with patch.object(browser_session, "_fill_field") as fill_field:
                            result = manager.execute(
                                ToolActionRequest(
                                    adapter_name="browser_session",
                                    action="fill_form",
                                    parameters={
                                        "fields": [
                                            {
                                                "label": "Country",
                                                "value": "Vietnam",
                                                "type": "select",
                                                "options": ["Vietnam", "Thailand"],
                                                "target_role": "combobox",
                                                "testid": "country-select",
                                            },
                                        ],
                                    },
                                    policy_approved=True,
                                )
                            )

            self.assertEqual(result["status"], "completed")
            timeline = result["output"]["evidence"]["timeline"]
            self.assertEqual(timeline[0]["action"], "select_option")
            self.assertEqual(timeline[0]["evidence"]["selector"], '[data-testid="country-select"]')
            self.assertEqual(timeline[0]["evidence"]["execution_lane"], "playwright")
            select_locator.assert_called_once_with('[data-testid="country-select"]', "Vietnam")
            fill_field.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_captcha_blocks_before_action(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session, "_fill_field") as fill_field:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="fill_form",
                        parameters={
                            "visible_text": "Please solve CAPTCHA before continuing",
                            "fields": [{"label": "Email", "value": "demo@example.com", "type": "email"}],
                        },
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("CAPTCHA", result["detail"])
            fill_field.assert_not_called()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_form_cookie_banner_recovery_runs_before_fields(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session,
                "_click_text",
                return_value={"status": "completed", "detail": "accepted", "evidence": {"label": "Accept necessary"}},
            ) as click_text:
                with patch.object(
                    browser_session,
                    "_fill_field",
                    return_value={"status": "completed", "detail": "filled", "evidence": {"label": "Email"}},
                ):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="fill_form",
                            parameters={
                                "cookie_banner_label": "Accept necessary",
                                "fields": [{"label": "Email", "value": "demo@example.com", "type": "email"}],
                            },
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["timeline"][0]["action"], "cookie_banner_recovery")
            click_text.assert_called_once()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_post_submit_classifies_success_and_validation_error(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            success = browser_session._classify_registration_post_submit(
                {"observed": True, "ui_changed": True, "visible_text": "Welcome. Account created successfully."},
                clicked_label="Create account",
            )
            validation = browser_session._classify_registration_post_submit(
                {"observed": True, "ui_changed": True, "visible_text": "Email is invalid. Please try again."},
                clicked_label="Create account",
            )

            self.assertEqual(success["status"], "success")
            self.assertEqual(validation["status"], "validation_error")
            self.assertEqual(validation["blocking_reason"], "validation")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_recognizes_generic_browser_process_name(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                return_value={
                    "status": "completed",
                    "detail": "windows",
                    "evidence": {
                        "window_count": 1,
                        "items": [{"process_name": "browser", "window_title": "Facebook - Coc Coc", "id": 1}],
                    },
                },
            ):
                windows = browser_session._browser_windows(timeout_seconds=5)

            self.assertEqual(len(windows), 1)
            self.assertEqual(windows[0]["process_name"], "browser")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_observe_page_falls_back_to_windows_ocr(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "observe_page", return_value=None):
                with patch.object(
                    browser_session.browser_adapter,
                    "execute",
                    return_value={"status": "completed", "detail": "opened", "evidence": {"url": "https://facebook.com"}},
                ):
                    with patch.object(
                        browser_session.gui_adapter,
                        "execute",
                        side_effect=[
                            {
                                "status": "completed",
                                "detail": "windows",
                                "evidence": {
                                    "window_count": 1,
                                    "items": [{"process_name": "msedge", "window_title": "Facebook", "id": 1}],
                                },
                            },
                            {
                                "status": "completed",
                                "detail": "activated",
                                "evidence": {"window_title": "Facebook", "activated": True},
                            },
                            {
                                "status": "completed",
                                "detail": "captured",
                                "evidence": {"screenshot_path": str(outputs_dir / "facebook.png")},
                            },
                            {
                                "status": "completed",
                                "detail": "ocr",
                                "evidence": {
                                    "text": "Facebook Test Page Posts About",
                                    "engine": "windows_ocr",
                                    "line_count": 3,
                                },
                            },
                        ],
                    ):
                        with patch.object(
                            browser_session.inspector,
                            "describe_screen",
                            return_value={"supported": False, "detail": "vision unavailable"},
                        ):
                            with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="browser_session",
                                        action="observe_page",
                                        target="https://facebook.com",
                                        parameters={"window_title_hint": "Facebook"},
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "completed")
            self.assertIn("Facebook Test Page", result["output"]["evidence"]["visible_text"])
            self.assertEqual(result["output"]["evidence"]["model"], "windows_ocr")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_reports_detached_desktop_session_cleanly(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "observe_page", return_value=None):
                with patch.object(
                    browser_session.browser_adapter,
                    "execute",
                    return_value={"status": "completed", "detail": "opened", "evidence": {"url": "https://example.com"}},
                ):
                    with patch.object(
                        browser_session.gui_adapter,
                        "execute",
                        side_effect=[
                            {"status": "completed", "detail": "windows", "evidence": {"window_count": 0, "items": []}},
                            {
                                "status": "completed",
                                "detail": "captured",
                                "evidence": {"screenshot_path": str(outputs_dir / "capture.png")},
                            },
                            {
                                "status": "completed",
                                "detail": "ocr",
                                "evidence": {"text": "", "engine": "windows_ocr", "line_count": 0},
                            },
                        ],
                    ):
                        with patch.object(
                            browser_session.inspector,
                            "describe_screen",
                            return_value={"supported": False, "detail": "vision unavailable"},
                        ):
                            with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                result = manager.execute(
                                    ToolActionRequest(
                                        adapter_name="browser_session",
                                        action="observe_page",
                                        target="https://example.com",
                                        parameters={"window_title_hint": "example.com"},
                                        policy_approved=True,
                                    )
                                )

            self.assertEqual(result["status"], "blocked")
            self.assertIn("active desktop session", result["detail"])
            self.assertFalse(result["output"]["evidence"]["desktop_session_attached"])
            self.assertEqual(result["output"]["evidence"]["safety_event"], "desktop_session_detached")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_marks_target_not_visible_when_label_cannot_be_found(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                side_effect=[
                    {
                        "status": "completed",
                        "detail": "windows",
                        "evidence": {
                            "window_count": 1,
                            "items": [
                                {
                                    "id": 12,
                                    "process_id": 456,
                                    "window_handle": "ABCD",
                                    "process_name": "msedge",
                                    "window_title": "Facebook",
                                }
                            ],
                        },
                    },
                    {
                        "status": "completed",
                        "detail": "windows",
                        "evidence": {
                            "window_count": 1,
                            "items": [
                                {
                                    "id": 12,
                                    "process_id": 456,
                                    "window_handle": "ABCD",
                                    "process_name": "msedge",
                                    "window_title": "Facebook",
                                }
                            ],
                        },
                    },
                    {
                        "status": "completed",
                        "detail": "activated",
                        "evidence": {"window_title": "Facebook", "activated": True},
                    },
                    {
                        "status": "completed",
                        "detail": "captured",
                        "evidence": {"screenshot_path": str(outputs_dir / "capture.png")},
                    },
                    {
                        "status": "completed",
                        "detail": "windows",
                        "evidence": {
                            "window_count": 1,
                            "items": [
                                {
                                    "id": 12,
                                    "process_id": 456,
                                    "window_handle": "ABCD",
                                    "process_name": "msedge",
                                    "window_title": "Facebook",
                                }
                            ],
                        },
                    },
                    {
                        "status": "completed",
                        "detail": "windows",
                        "evidence": {
                            "window_count": 1,
                            "items": [
                                {
                                    "id": 12,
                                    "process_id": 456,
                                    "window_handle": "ABCD",
                                    "process_name": "msedge",
                                    "window_title": "Facebook",
                                }
                            ],
                        },
                    },
                    {
                        "status": "completed",
                        "detail": "activated",
                        "evidence": {"window_title": "Facebook", "activated": True},
                    },
                    {
                        "status": "completed",
                        "detail": "captured",
                        "evidence": {"screenshot_path": str(outputs_dir / "capture-retry.png")},
                    },
                ],
            ):
                with patch.object(
                    browser_session.inspector,
                    "locate_click_target",
                    return_value={
                        "supported": True,
                        "found": False,
                        "confidence": 0.22,
                        "reason": "label not visible",
                    },
                ):
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="click_text",
                            target="Create new account",
                            parameters={"window_title_hint": "Facebook"},
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["failure_category"], "verification_failed")
            self.assertEqual(result["output"]["evidence"]["safety_event"], "target_not_visible")
            self.assertEqual(result["output"]["evidence"]["locate_attempts"], 2)
            self.assertEqual(result["output"]["evidence"]["reason"], "label not visible")
            self.assertEqual(result["output"]["evidence"]["recovery"]["action"], "requery_snapshot")
            failure_report = result["output"]["evidence"]["browser_agent"]["failure_report"]
            self.assertEqual(failure_report["failure_category"], "not_actionable")
            self.assertEqual(failure_report["stage"], "resolve")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_reacquires_target_before_blocking(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                side_effect=[
                    {
                        "status": "completed",
                        "detail": "windows",
                        "evidence": {
                            "window_count": 1,
                            "items": [{"id": 12, "process_id": 456, "window_handle": "ABCD", "process_name": "msedge", "window_title": "Facebook"}],
                        },
                    },
                    {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 12, "process_id": 456, "window_handle": "ABCD", "process_name": "msedge", "window_title": "Facebook"}]}},
                    {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
                    {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "capture-1.png")}},
                    {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 12, "process_id": 456, "window_handle": "ABCD", "process_name": "msedge", "window_title": "Facebook"}]}},
                    {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
                    {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "capture-2.png")}},
                    {"status": "completed", "detail": "clicked", "evidence": {"x": 420, "y": 210, "clicked": True}},
                ],
            ) as gui_execute:
                with patch.object(
                    browser_session.inspector,
                    "locate_click_target",
                    side_effect=[
                        {"supported": True, "found": False, "confidence": 0.21, "reason": "first frame missed"},
                        {"supported": True, "found": True, "confidence": 0.88, "x": 420, "y": 210, "reason": "reacquired on second frame"},
                    ],
                ) as locate:
                    with patch.object(
                        browser_session,
                        "_observe_post_action",
                        return_value={"observed": True, "ui_changed": True, "summary": "Dialog opened.", "visible_text": "Create new account", "model": "vision-model"},
                    ):
                        with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                            result = manager.execute(
                                ToolActionRequest(
                                    adapter_name="browser_session",
                                    action="click_text",
                                    target="Create new account",
                                    parameters={"window_title_hint": "Facebook"},
                                    policy_approved=True,
                                )
                            )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["locate_attempts"], 2)
            self.assertEqual(result["output"]["evidence"]["reason"], "reacquired on second frame")
            self.assertEqual(gui_execute.call_count, 8)
            self.assertEqual(locate.call_count, 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_click_text_blocks_ambiguous_low_confidence_target(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                side_effect=[
                    {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 12, "process_id": 456, "window_handle": "ABCD", "process_name": "msedge", "window_title": "Facebook"}]}},
                    {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 12, "process_id": 456, "window_handle": "ABCD", "process_name": "msedge", "window_title": "Facebook"}]}},
                    {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
                    {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "capture.png")}},
                    {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 12, "process_id": 456, "window_handle": "ABCD", "process_name": "msedge", "window_title": "Facebook"}]}},
                    {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
                    {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "capture-retry.png")}},
                ],
            ):
                with patch.object(
                    browser_session.inspector,
                    "locate_click_target",
                    return_value={
                        "supported": True,
                        "found": True,
                        "confidence": 0.63,
                        "x": 420,
                        "y": 210,
                        "reason": "two matching buttons are visible",
                        "matched_text": "Continue",
                        "element_role": "button",
                        "ambiguous": True,
                        "alternatives": ["top Continue", "bottom Continue"],
                    },
                ) as locate:
                    result = manager.execute(
                        ToolActionRequest(
                            adapter_name="browser_session",
                            action="click_text",
                            target="Continue",
                            parameters={
                                "window_title_hint": "Facebook",
                                "target_role": "button",
                                "nearby_text": "Create new account",
                                "ordinal": "second",
                            },
                            policy_approved=True,
                        )
                    )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["failure_category"], "verification_failed")
            evidence = result["output"]["evidence"]
            self.assertEqual(evidence["safety_event"], "ambiguous_target")
            self.assertEqual(evidence["alternatives"], ["top Continue", "bottom Continue"])
            self.assertEqual(evidence["semantic_target"]["nearby_text"], "Create new account")
            context = locate.call_args.kwargs["context"]
            self.assertIn("Expected element role: button", context)
            self.assertIn("Ordinal hint among similar matches: second", context)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_fill_field_reacquires_target_before_typing(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(browser_session.debug_bridge, "fill_field", return_value=None):
                with patch.object(browser_session.extension_bridge, "fill_field", return_value=None):
                    with patch.object(
                        browser_session.gui_adapter,
                        "execute",
                        side_effect=[
                            {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 1, "process_id": 321, "window_handle": "FACE", "process_name": "msedge", "window_title": "Facebook"}]}},
                            {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 1, "process_id": 321, "window_handle": "FACE", "process_name": "msedge", "window_title": "Facebook"}]}},
                            {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
                            {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "field-1.png")}},
                            {"status": "completed", "detail": "windows", "evidence": {"window_count": 1, "items": [{"id": 1, "process_id": 321, "window_handle": "FACE", "process_name": "msedge", "window_title": "Facebook"}]}},
                            {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
                            {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "field-2.png")}},
                            {"status": "completed", "detail": "clicked", "evidence": {"x": 320, "y": 260, "clicked": True}},
                            {"status": "completed", "detail": "GUI key sequence sent.", "evidence": {"window_title": "Facebook", "keys": "^a{BACKSPACE}demo@example.com"}},
                        ],
                    ) as gui_execute:
                        with patch.object(
                            browser_session.inspector,
                            "locate_click_target",
                            side_effect=[
                                {"supported": True, "found": False, "confidence": 0.11, "reason": "field hidden in first frame"},
                                {"supported": True, "found": True, "confidence": 0.92, "x": 320, "y": 260, "reason": "field visible after reacquire"},
                            ],
                        ) as locate:
                            with patch.object(
                                browser_session,
                                "_observe_post_action",
                                return_value={"observed": True, "ui_changed": True, "summary": "Field filled.", "visible_text": "demo@example.com", "model": "vision-model"},
                            ):
                                with patch("ecosystem.domains.desktop_control.browser_session_tool_adapter.time.sleep"):
                                    result = manager.execute(
                                        ToolActionRequest(
                                            adapter_name="browser_session",
                                            action="fill_field",
                                            target="Email",
                                            parameters={"value": "demo@example.com", "window_title_hint": "Facebook"},
                                            policy_approved=True,
                                        )
                                    )

            self.assertEqual(result["status"], "completed")
            self.assertEqual(result["output"]["evidence"]["locate_attempts"], 2)
            self.assertEqual(result["output"]["evidence"]["reason"], "field visible after reacquire")
            self.assertEqual(gui_execute.call_count, 9)
            self.assertEqual(locate.call_count, 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_gui_launch_process_marks_desktop_session_detached_when_no_window_appears(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)

            launched_process = unittest.mock.Mock()
            launched_process.pid = 43210
            launched_process.poll.return_value = None

            with patch.object(manager.adapters["gui"], "prefer_broker", False):
                with patch("ecosystem.domains.desktop_control.gui_tool_adapter.subprocess.Popen", return_value=launched_process):
                    with patch.object(manager.adapters["gui"], "_wait_for_visible_window", return_value=[]):
                        result = manager.execute(
                            ToolActionRequest(
                                adapter_name="gui",
                                action="launch_process",
                                target="msedge",
                                policy_approved=True,
                            )
                        )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["failure_category"], "verification_failed")
            self.assertEqual(result["output"]["evidence"]["safety_event"], "desktop_session_detached")
            self.assertEqual(result["output"]["evidence"]["pid"], 43210)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_type_text_uses_gui_send_keys(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                return_value={
                    "status": "completed",
                    "detail": "GUI key sequence sent.",
                    "evidence": {"window_title": "Facebook", "keys": "hello{ENTER}"},
                },
            ) as gui_execute:
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="type_text",
                        target="Facebook",
                        parameters={"text": "hello", "submit": True},
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["output"]["evidence"]["submitted"])
            self.assertEqual(result["output"]["evidence"]["keys"], "hello{ENTER}")
            gui_execute.assert_called_once()
            request = gui_execute.call_args.args[0]
            self.assertFalse(request.parameters["allow_active_window_fallback"])
            self.assertTrue(request.parameters["require_target_match"])
            self.assertEqual(request.parameters["expected_process_id"], 0)
            self.assertEqual(request.parameters["expected_window_handle"], "")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_windows_exposes_window_identity_fields(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                return_value={
                    "status": "completed",
                    "detail": "windows",
                    "evidence": {
                        "window_count": 1,
                        "items": [
                            {
                                "id": 1,
                                "process_id": 456,
                                "window_handle": "ABCD",
                                "process_name": "msedge",
                                "window_title": "Facebook",
                            }
                        ],
                    },
                },
            ):
                windows = browser_session._browser_windows(timeout_seconds=5)

            self.assertEqual(len(windows), 1)
            self.assertEqual(windows[0]["process_id"], 456)
            self.assertEqual(windows[0]["window_handle"], "ABCD")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_browser_session_type_text_propagates_window_mismatch_block(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"software_tools_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
            browser_session = manager.adapters["browser_session"]

            with patch.object(
                browser_session.gui_adapter,
                "execute",
                return_value={
                    "status": "blocked",
                    "detail": "Refused to send keys because the active window did not match the requested target.",
                    "evidence": {"window_title": "Facebook", "active_window_title": "Telegram", "target_matched": False},
                    "failure_category": "verification_failed",
                },
            ):
                result = manager.execute(
                    ToolActionRequest(
                        adapter_name="browser_session",
                        action="type_text",
                        target="Facebook",
                        parameters={"text": "hello"},
                        policy_approved=True,
                    )
                )

            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["failure_category"], "verification_failed")
            self.assertEqual(result["output"]["evidence"]["active_window_title"], "Telegram")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
