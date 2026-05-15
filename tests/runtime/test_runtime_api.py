import asyncio
import unittest
import uuid
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient

import apps.api as api_module
from ecosystem.runtime.autonomy_lifecycle import VerificationCheck
from ecosystem.runtime.task_lifecycle import AutonomyTaskRecord
from ecosystem.runtime.workflow_engine import WorkflowRecord, WorkflowStepRecord


class RuntimeApiTests(unittest.TestCase):
    def test_read_json_file_accepts_utf8_bom_state_files(self) -> None:
        root = Path(api_module.get_settings().tmp_dir) / f"runtime_api_state_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        path = root / "status.json"
        path.write_text('{"status": "running"}', encoding="utf-8-sig")

        payload = api_module._read_json_file(path)

        self.assertEqual(payload["status"], "running")

    def test_health_returns_build_and_runtime_summary(self) -> None:
        mocked = {
            "status": "ok",
            "service": "runtime_api",
            "build_id": "runtime-test123",
            "api_pid": 321,
            "runtime_service": {"status": "running", "supervisor_pid": 456, "port": 8002},
            "gui_broker": {"status": "running", "available": True, "desktop_session_attached": True},
        }
        with patch("apps.api._health_payload", return_value=mocked):
            with TestClient(api_module.app) as client:
                response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["build_id"], "runtime-test123")
        self.assertEqual(payload["runtime_service"]["supervisor_pid"], 456)
        self.assertTrue(payload["gui_broker"]["desktop_session_attached"])

    def test_root_returns_runtime_api_payload(self) -> None:
        mocked = {
            "status": "ok",
            "service": "runtime_api",
            "build_id": "runtime-test123",
            "api_pid": 321,
            "runtime_service": {"status": "running"},
            "gui_broker": {"status": "running", "available": True},
        }
        with patch("apps.api._health_payload", return_value=mocked):
            with TestClient(api_module.app) as client:
                response = client.get("/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["service"], "runtime_api")
        self.assertIn("Runtime API", payload["message"])
        self.assertEqual(payload["runtime_debug"], "/runtime/debug")

    def test_dashboard_routes_return_html_shell(self) -> None:
        dashboard_paths = ["/dashboard", "/dashboard/", "/dashboard/index.html"]
        with TestClient(api_module.app) as client:
            for path in dashboard_paths:
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("text/html", response.headers["content-type"])
                    self.assertIn("JARVIS Dashboard", response.text)
                    self.assertIn("/chat", response.text)

    def test_dashboard_html_contains_chat_only_controls(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        self.assertIn('id="message"', response.text)
        self.assertIn('id="send"', response.text)
        self.assertIn('id="cancel-chat"', response.text)
        self.assertIn('id="load-history"', response.text)
        self.assertIn('id="clear-chat"', response.text)
        self.assertIn('id="tab-graph"', response.text)
        self.assertIn('src="/repo-graph"', response.text)
        self.assertIn('fetch("/chat"', response.text)
        self.assertIn('fetch("/chat/cancel"', response.text)
        self.assertIn('new URL("/chat/history"', response.text)

    def test_dashboard_html_is_chat_only_shell(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/dashboard")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('id="live-demo"', response.text)
        self.assertNotIn("/dashboard/api/live-demo", response.text)
        self.assertNotIn("/dashboard/api/lab", response.text)
        self.assertNotIn("LAB promotion gates", response.text)
        self.assertNotIn("Eval registry", response.text)

    def test_repo_graph_routes_return_html_shell(self) -> None:
        repo_graph_paths = ["/repo-graph", "/repo-graph/", "/repo-graph/index.html"]
        with TestClient(api_module.app) as client:
            for path in repo_graph_paths:
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("text/html", response.headers["content-type"])
                    self.assertIn("Repo Graph View", response.text)

    def test_repo_graph_html_contains_focus_dimming_behavior(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/repo-graph")
        self.assertEqual(response.status_code, 200)
        self.assertIn("/repo-graph/data", response.text)
        self.assertIn("function focusFlow(flowId)", response.text)
        self.assertIn('id="search-input"', response.text)
        self.assertIn("function zoomCamera(factor, point)", response.text)
        self.assertIn("Wheel de zoom", response.text)
        self.assertIn("pointer-events:none", response.text)
        self.assertIn("focused", response.text)
        self.assertIn("dimmed", response.text)

    def test_repo_graph_data_endpoint_returns_snapshot(self) -> None:
        mocked = {
            "generated_at": "2026-04-14T00:00:00Z",
            "default_focus_flow_id": "office_assistant",
            "summary": {"node_count": 12, "edge_count": 18},
            "flows": [{"id": "office_assistant", "label": "Office Assistant", "module_ids": []}],
            "modules": [{"id": "orchestrator_kernel", "label": "Orchestrator Kernel"}],
            "nodes": [{"id": "flow:office_assistant", "label": "Office Assistant"}],
            "edges": [{"id": "edge-1", "source": "flow:office_assistant", "target": "module:orchestrator_kernel"}],
        }
        with patch.object(api_module.repo_graph_view, "build_payload", return_value=mocked):
            with TestClient(api_module.app) as client:
                response = client.get("/repo-graph/data")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["default_focus_flow_id"], "office_assistant")
        self.assertEqual(payload["summary"]["node_count"], 12)

    def test_repo_graph_resolve_scope_endpoint_returns_scope_pack(self) -> None:
        mocked = {
            "mode": "module_fix",
            "target_module": "browser_automation",
            "confidence": 0.9,
            "allowed_paths": ["ecosystem/domains/desktop_control/browser_debug.py"],
            "read_order": ["ecosystem/domains/desktop_control/browser_debug.py"],
            "tests": ["tests/test_browser_debug.py"],
        }
        with patch.object(api_module.scope_resolver, "resolve_scope", return_value=mocked) as resolver:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/repo-graph/resolve-scope",
                    json={
                        "task_text": "fix browser registration",
                        "current_file": "ecosystem/domains/desktop_control/browser_debug.py",
                        "mode": "fix",
                    },
                )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["target_module"], "browser_automation")
        self.assertIn("ecosystem/domains/desktop_control/browser_debug.py", payload["allowed_paths"])
        resolver.assert_called_once()

    def test_removed_legacy_dashboard_routes_still_404(self) -> None:
        dashboard_paths = [
            "/dashboard/summary",
            "/dashboard/events",
            "/dashboard/observatory.html",
            "/dashboard/maintenance.html",
        ]
        with TestClient(api_module.app) as client:
            for path in dashboard_paths:
                with self.subTest(path=path):
                    response = client.get(path)
                    self.assertEqual(response.status_code, 404)

    def test_dashboard_lab_endpoint_returns_404(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/dashboard/api/lab")
        self.assertEqual(response.status_code, 404)

    def test_dashboard_live_demo_endpoint_returns_404(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/dashboard/api/live-demo")
        self.assertEqual(response.status_code, 404)

    def test_chat_endpoint_proxies_run_turn(self) -> None:
        mocked = AsyncMock(return_value={"content": "Xin chao", "model": "gemma", "mode": "chat"})
        with patch("apps.api.run_turn", new=mocked):
            with TestClient(api_module.app) as client:
                response = client.post("/chat", json={"message": "hi"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["content"], "Xin chao")
        mocked.assert_awaited_once_with("hi", session_id=None, chat_mode="auto")

    def test_chat_turn_timeout_budget_scales_above_single_generation_timeout(self) -> None:
        settings = SimpleNamespace(ollama_generation_timeout=60)
        self.assertEqual(api_module._chat_turn_timeout_seconds(settings), 180)

    def test_chat_endpoint_passes_optional_session_id(self) -> None:
        mocked = AsyncMock(return_value={"content": "Xin chao", "model": "gemma", "mode": "chat"})
        with patch("apps.api.run_turn", new=mocked):
            with TestClient(api_module.app) as client:
                response = client.post("/chat", json={"message": "hi", "session_id": "operator-a"})
        self.assertEqual(response.status_code, 200)
        mocked.assert_awaited_once_with("hi", session_id="operator-a", chat_mode="auto")

    def test_chat_endpoint_passes_chat_mode(self) -> None:
        mocked = AsyncMock(return_value={"content": "Xin chao", "model": "gemma", "mode": "chat"})
        with patch("apps.api.run_turn", new=mocked):
            with TestClient(api_module.app) as client:
                response = client.post("/chat", json={"message": "hi", "chat_mode": "actions"})
        self.assertEqual(response.status_code, 200)
        mocked.assert_awaited_once_with("hi", session_id=None, chat_mode="actions")

    def test_chat_endpoint_rejects_duplicate_active_session(self) -> None:
        task_key = api_module._chat_task_key("operator-a")
        existing_task = Mock()
        existing_task.done.return_value = False
        api_module._CHAT_TASKS[task_key] = existing_task
        try:
            with TestClient(api_module.app) as client:
                response = client.post("/chat", json={"message": "hi", "session_id": "operator-a"})
            self.assertEqual(response.status_code, 409)
            self.assertIn("already running", response.json()["detail"])
        finally:
            api_module._CHAT_TASKS.pop(task_key, None)

    def test_chat_cancel_endpoint_returns_idle_when_no_active_task(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.post("/chat/cancel", json={"session_id": "operator-a"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "idle", "session_id": "operator-a", "cancelled": False},
        )

    def test_chat_cancel_endpoint_cancels_active_task(self) -> None:
        task_key = api_module._chat_task_key("operator-a")
        loop = asyncio.new_event_loop()
        task = loop.create_task(asyncio.sleep(60))
        api_module._CHAT_TASKS[task_key] = task
        try:
            with TestClient(api_module.app) as client:
                response = client.post("/chat/cancel", json={"session_id": "operator-a"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(
                response.json(),
                {"status": "cancelling", "session_id": "operator-a", "cancelled": True},
            )
            self.assertTrue(task.cancelled() or task.cancelling())
        finally:
            task.cancel()
            with suppress(BaseException):
                loop.run_until_complete(task)
            api_module._CHAT_TASKS.pop(task_key, None)
            loop.close()

    def test_chat_history_endpoint_returns_recent_messages(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "xin chao"},
        ]
        with patch("apps.api._chat_history", return_value=fake_history):
            with TestClient(api_module.app) as client:
                response = client.get("/chat/history?limit=2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["role"], "user")
        self.assertEqual(response.json()[1]["content"], "xin chao")

    def test_chat_history_endpoint_uses_optional_session_id(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = [{"role": "user", "content": "hello"}]
        with patch("apps.api._chat_history", return_value=fake_history) as history_factory:
            with TestClient(api_module.app) as client:
                response = client.get("/chat/history?limit=1&session_id=operator-a")
        self.assertEqual(response.status_code, 200)
        history_factory.assert_called_once_with(session_id="operator-a")

    def test_browser_extension_status_endpoint_returns_snapshot(self) -> None:
        with patch.object(
            api_module.browser_automation_module,
            "extension_snapshot",
            return_value={"status": "running", "available": True},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/browser-extension/status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])

    def test_browser_extension_session_endpoint_updates_state(self) -> None:
        with patch.object(
            api_module.browser_automation_module.extension_bridge,
            "update_session",
            return_value={"session_id": "tab-1", "url": "https://www.facebook.com/"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/browser-extension/session",
                    json={
                        "session_id": "tab-1",
                        "browser_name": "coccoc",
                        "url": "https://www.facebook.com/",
                        "title": "Facebook",
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["session_id"], "tab-1")
        mocked.assert_called_once()

    def test_browser_extension_session_endpoint_accepts_cors_preflight(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.options(
                "/browser-extension/session",
                headers={
                    "Origin": "chrome-extension://jarvis-test",
                    "Access-Control-Request-Method": "POST",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("access-control-allow-origin"), "*")
        allowed_methods = response.headers.get("access-control-allow-methods", "")
        self.assertIn("POST", allowed_methods)

    def test_browser_extension_commands_next_endpoint_returns_command(self) -> None:
        with patch.object(
            api_module.browser_automation_module.extension_bridge,
            "next_command",
            return_value={"command_id": "extcmd-1", "command_type": "click_text"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.get(
                    "/browser-extension/commands/next?session_id=tab-1&url=https://www.facebook.com/&title=Facebook"
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["command_id"], "extcmd-1")
        mocked.assert_called_once_with(
            session_id="tab-1",
            page_url="https://www.facebook.com/",
            page_title="Facebook",
            browser_name="",
            tab_id=0,
            window_id=0,
        )

    def test_browser_extension_commands_next_endpoint_forwards_browser_context(self) -> None:
        with patch.object(
            api_module.browser_automation_module.extension_bridge,
            "next_command",
            return_value={"command_id": "extcmd-1", "command_type": "click_text"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.get(
                    "/browser-extension/commands/next?session_id=tab-2&url=https://www.facebook.com/&title=Facebook&browser_name=coccoc&tab_id=21&window_id=9"
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["command_id"], "extcmd-1")
        mocked.assert_called_once_with(
            session_id="tab-2",
            page_url="https://www.facebook.com/",
            page_title="Facebook",
            browser_name="coccoc",
            tab_id=21,
            window_id=9,
        )

    def test_browser_extension_commands_complete_endpoint_returns_404_when_missing(self) -> None:
        with patch.object(
            api_module.browser_automation_module.extension_bridge,
            "complete_command",
            side_effect=KeyError("missing command"),
        ):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/browser-extension/commands/extcmd-1/complete",
                    json={"status": "failed", "detail": "missing"},
                )
        self.assertEqual(response.status_code, 404)
        self.assertIn("missing command", response.json()["detail"])

    def test_traces_live_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.graph_runtime_monitor, "snapshot", return_value={"active_trace_id": None}):
            with TestClient(api_module.app) as client:
                response = client.get("/traces/live")
        self.assertEqual(response.status_code, 200)
        self.assertIn("active_trace_id", response.json())

    def test_traces_replay_endpoint_returns_payload(self) -> None:
        mocked = {"status": "ready", "trace_id": "trace-1", "node_path": ["analysis", "reasoning"]}
        with patch.object(api_module.graph_runtime_monitor, "replay_last_failed_trace", return_value=mocked):
            with TestClient(api_module.app) as client:
                response = client.post("/traces/replay")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["trace_id"], "trace-1")

    def test_traces_compare_endpoint_returns_payload(self) -> None:
        mocked = {"status": "ready", "before_trace_id": "trace-1", "after_trace_id": "trace-2"}
        with patch.object(api_module.graph_runtime_monitor, "compare_traces", return_value=mocked):
            with TestClient(api_module.app) as client:
                response = client.post("/traces/compare")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["after_trace_id"], "trace-2")

    def test_tools_channel_gateway_endpoint_returns_snapshot(self) -> None:
        with patch("apps.api.execute_service_tool_sync", return_value=None), patch.object(
            api_module.channel_gateway_module,
            "runtime_snapshot",
            return_value={"status": "ready", "available": True, "detail": "telegram=ready"},
        ), patch.object(
            api_module,
            "_channel_gateway_snapshot",
            return_value={"status": "ready", "available": True, "detail": "telegram=ready"},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/channel-gateway")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])

    def test_tools_voice_pipeline_endpoint_returns_snapshot(self) -> None:
        with patch("apps.api.execute_service_tool_sync", return_value=None), patch.object(
            api_module.voice_pipeline_module,
            "snapshot",
            return_value={"status": "ready", "available": True, "detail": "stt=configured"},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/voice-pipeline")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])

    def test_tools_voice_pipeline_endpoint_prefers_service_skill_when_available(self) -> None:
        with patch(
            "apps.api.execute_service_tool_sync",
            return_value={"status": "ready", "available": True, "detail": "service stt=configured"},
        ) as external_runner, patch.object(api_module.voice_pipeline_module, "snapshot") as local_snapshot:
            with TestClient(api_module.app) as client:
                response = client.get("/tools/voice-pipeline")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["detail"], "service stt=configured")
        external_runner.assert_called_once()
        local_snapshot.assert_not_called()

    def test_tools_office_assistant_endpoint_returns_snapshot(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "snapshot",
            return_value={"status": "partial", "available": True, "detail": "gmail=ready | drive=blocked | calendar=ready"},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/office-assistant")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])

    def test_integrations_telegram_health_returns_snapshot(self) -> None:
        with patch("apps.api.execute_service_tool_sync", return_value=None), patch.object(
            api_module.channel_gateway_module,
            "telegram_snapshot",
            return_value={"status": "partial", "available": True, "auth_status": "configured"},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/integrations/telegram/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "partial")

    def test_integrations_zalo_health_returns_snapshot(self) -> None:
        with patch("apps.api.execute_service_tool_sync", return_value=None), patch.object(
            api_module.channel_gateway_module,
            "zalo_snapshot",
            return_value={"status": "partial", "available": True, "auth_status": "configured"},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/integrations/zalo/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "partial")

    def test_integrations_telegram_webhook_proxies_to_channel_gateway(self) -> None:
        mocked = AsyncMock(return_value={"status": "completed", "detail": "Telegram webhook processed."})
        with patch("apps.api.execute_service_tool", new=AsyncMock(return_value=None)), patch.object(api_module.channel_gateway_module.telegram, "verify_webhook_secret", return_value=True) as verify:
            with patch.object(api_module.channel_gateway_module.telegram, "handle_webhook", new=mocked):
                with TestClient(api_module.app) as client:
                    response = client.post(
                        "/integrations/telegram/webhook",
                        headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
                        json={
                            "update_id": 1001,
                            "message": {
                                "message_id": 77,
                                "chat": {"id": 42, "type": "private"},
                                "text": "hello",
                            },
                        },
                    )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        verify.assert_called_once_with("secret")
        mocked.assert_awaited_once()
        self.assertEqual(mocked.await_args.args[0]["update_id"], 1001)
        self.assertIs(mocked.await_args.kwargs["turn_runner"], api_module.run_turn)

    def test_integrations_zalo_webhook_proxies_to_channel_gateway(self) -> None:
        mocked = AsyncMock(return_value={"status": "completed", "detail": "Zalo webhook processed."})
        with patch("apps.api.execute_service_tool", new=AsyncMock(return_value=None)), patch.object(api_module.channel_gateway_module.zalo, "verify_webhook_secret", return_value=True) as verify:
            with patch.object(api_module.channel_gateway_module.zalo, "handle_webhook", new=mocked):
                with TestClient(api_module.app) as client:
                    response = client.post(
                        "/integrations/zalo/webhook",
                        headers={"X-Zalo-Webhook-Secret": "secret"},
                        json={
                            "event_name": "user_send_text",
                            "sender": {"id": "u-42"},
                            "message": {"msg_id": "zmsg-1", "text": "hello"},
                        },
                    )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        verify.assert_called_once_with("secret")
        mocked.assert_awaited_once()
        self.assertEqual(mocked.await_args.args[0]["event_name"], "user_send_text")
        self.assertIs(mocked.await_args.kwargs["turn_runner"], api_module.run_turn)

    def test_integrations_telegram_webhook_rejects_secret_mismatch(self) -> None:
        with patch("apps.api.execute_service_tool", new=AsyncMock(return_value=None)), patch.object(api_module.channel_gateway_module.telegram, "verify_webhook_secret", return_value=False):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/integrations/telegram/webhook",
                    headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
                    json={"update_id": 1001, "message": {"chat": {"id": 42}}},
                )
        self.assertEqual(response.status_code, 403)
        self.assertIn("secret mismatch", response.json()["detail"])

    def test_integrations_zalo_webhook_rejects_secret_mismatch(self) -> None:
        with patch("apps.api.execute_service_tool", new=AsyncMock(return_value=None)), patch.object(api_module.channel_gateway_module.zalo, "verify_webhook_secret", return_value=False):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/integrations/zalo/webhook",
                    headers={"X-Zalo-Webhook-Secret": "wrong"},
                    json={"sender": {"id": "u-42"}, "message": {"text": "hello"}},
                )
        self.assertEqual(response.status_code, 403)
        self.assertIn("secret mismatch", response.json()["detail"])

    def test_integrations_telegram_webhook_prefers_service_skill_when_available(self) -> None:
        with patch(
            "apps.api.execute_service_tool",
            new=AsyncMock(return_value={"status": "completed", "detail": "Telegram webhook processed by skill."}),
        ) as external_runner, patch.object(api_module.channel_gateway_module.telegram, "verify_webhook_secret") as verify:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/integrations/telegram/webhook",
                    headers={"X-Telegram-Bot-Api-Secret-Token": "secret"},
                    json={"update_id": 1001, "message": {"chat": {"id": 42}, "text": "hello"}},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["detail"], "Telegram webhook processed by skill.")
        external_runner.assert_awaited_once()
        verify.assert_not_called()

    def test_office_email_triage_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "email_triage",
            return_value={"status": "completed", "detail": "triaged", "items": [], "message_count": 0},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post("/office/email-triage", json={"query": "in:inbox", "max_results": 4})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        mocked.assert_called_once_with(query="in:inbox", max_results=4, timeout_seconds=20)

    def test_office_email_stats_today_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "email_stats_today",
            return_value={"status": "completed", "detail": "stats", "stats": {"unread_count": 1}},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post("/office/email-stats-today", json={"query": "newer_than:1d", "max_results": 10})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        mocked.assert_called_once_with(query="newer_than:1d", max_results=10, timeout_seconds=20)

    def test_office_calendar_agenda_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "calendar_agenda",
            return_value={"status": "completed", "detail": "agenda", "items": [], "event_count": 0},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/office/calendar-agenda",
                    json={"calendar_id": "team", "days_ahead": 2, "max_results": 5},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        mocked.assert_called_once_with(
            calendar_id="team",
            days_ahead=2,
            max_results=5,
            query="",
            timeout_seconds=20,
        )

    def test_office_meeting_prep_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "meeting_prep",
            return_value={"status": "completed", "detail": "prep", "meeting_event": {"id": "event-1"}},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/office/meeting-prep",
                    json={
                        "event_id": "event-1",
                        "calendar_id": "primary",
                        "days_ahead": 3,
                        "email_max_results": 4,
                        "drive_page_size": 2,
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        mocked.assert_called_once_with(
            event_id="event-1",
            calendar_id="primary",
            days_ahead=3,
            email_query="",
            email_max_results=4,
            drive_query="",
            drive_page_size=2,
            timeout_seconds=20,
        )

    def test_office_send_test_email_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "send_test_email",
            return_value={"status": "completed", "detail": "sent", "recipient": "a3ddesign84@gmail.com"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/office/send-test-email",
                    json={
                        "recipient": "a3ddesign84@gmail.com",
                        "subject": "Office send test",
                        "body_text": "This is a test email from JARVIS.",
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        mocked.assert_called_once_with(
            recipient="a3ddesign84@gmail.com",
            subject="Office send test",
            body_text="This is a test email from JARVIS.",
            timeout_seconds=20,
        )

    def test_office_draft_reply_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "draft_reply",
            return_value={"status": "completed", "detail": "drafted", "draft": {"recipient": "client@example.com"}},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/office/draft-reply",
                    json={
                        "message_id": "msg-1",
                        "instruction": "I will send this by EOD.",
                        "tone": "professional",
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")
        mocked.assert_called_once_with(
            message_id="msg-1",
            instruction="I will send this by EOD.",
            tone="professional",
            include_signature=True,
            signature_text="",
            timeout_seconds=20,
        )

    def test_office_send_email_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "send_email",
            return_value={"status": "needs_confirmation", "detail": "pending", "recipient": "client@example.com"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/office/send-email",
                    json={
                        "recipient": "client@example.com",
                        "subject": "Follow-up",
                        "body_text": "Here is the requested update.",
                        "cc": ["ops@example.com"],
                        "confirmed": False,
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "needs_confirmation")
        mocked.assert_called_once_with(
            recipient="client@example.com",
            subject="Follow-up",
            body_text="Here is the requested update.",
            cc=["ops@example.com"],
            bcc=[],
            thread_id="",
            confirmed=False,
            timeout_seconds=20,
        )

    def test_office_daily_brief_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.office_assistant_module,
            "daily_brief",
            return_value={
                "status": "partial",
                "detail": "brief",
                "focus_items": {"emails": [], "drive_files": [], "calendar_events": []},
            },
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/office/daily-brief",
                    json={
                        "email_max_results": 3,
                        "drive_page_size": 2,
                        "drive_modified_within_days": 5,
                        "calendar_days_ahead": 2,
                        "calendar_max_results": 4,
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "partial")
        mocked.assert_called_once_with(
            email_query="",
            email_max_results=3,
            drive_query="",
            drive_page_size=2,
            drive_modified_within_days=5,
            calendar_id="primary",
            calendar_days_ahead=2,
            calendar_max_results=4,
            timeout_seconds=20,
        )

    def test_autonomy_status_endpoint_returns_status(self) -> None:
        with patch.object(api_module.autonomy_controller, "snapshot", return_value={"status": "idle"}):
            with TestClient(api_module.app) as client:
                response = client.get("/autonomy/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "idle")

    def test_autonomy_lifecycle_endpoint_returns_latest_record(self) -> None:
        with patch("apps.api._read_json_file", return_value={"verification_status": "pass"}):
            with TestClient(api_module.app) as client:
                response = client.get("/autonomy/lifecycle")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["verification_status"], "pass")

    def test_autonomy_tasks_endpoint_returns_active_queue(self) -> None:
        fake_task = Mock()
        fake_task.__dataclass_fields__ = {}
        with patch.object(api_module.autonomy_task_queue, "list_records", return_value=[]):
            with TestClient(api_module.app) as client:
                response = client.get("/autonomy/tasks")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])

    def test_autonomy_workflows_endpoint_returns_active_workflows(self) -> None:
        with patch.object(api_module.autonomy_workflow_engine, "list_records", return_value=[]):
            with TestClient(api_module.app) as client:
                response = client.get("/autonomy/workflows")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])

    def test_autonomy_workflows_create_endpoint_creates_workflow(self) -> None:
        workflow = WorkflowRecord(
            workflow_id="workflow-1",
            goal="ship workflow engine",
            owner_agent="api",
            status="queued",
            steps=[
                WorkflowStepRecord(
                    step_id="step-1",
                    goal="Create workflow state machine",
                    owner_agent="planner",
                    status="ready",
                )
            ],
        )
        with patch.object(api_module.autonomy_workflow_engine, "create_workflow", return_value=workflow) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows",
                    json={
                        "goal": "ship workflow engine",
                        "steps": [{"step_id": "step-1", "goal": "Create workflow state machine"}],
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["item"]["workflow_id"], "workflow-1")
        mocked.assert_called_once()

    def test_autonomy_workflows_detail_endpoint_returns_404_when_missing(self) -> None:
        with patch.object(api_module.autonomy_workflow_engine, "get_workflow", return_value=None):
            with TestClient(api_module.app) as client:
                response = client.get("/autonomy/workflows/workflow-missing")
        self.assertEqual(response.status_code, 404)
        self.assertIn("Workflow not found", response.json()["detail"])

    def test_autonomy_workflows_start_step_endpoint_starts_next_step(self) -> None:
        workflow = WorkflowRecord(
            workflow_id="workflow-1",
            goal="ship workflow engine",
            owner_agent="api",
            status="running",
            current_step_id="step-1",
            steps=[
                WorkflowStepRecord(
                    step_id="step-1",
                    goal="Create workflow state machine",
                    owner_agent="planner",
                    status="planning",
                    task_id="task-1",
                )
            ],
        )
        with patch.object(api_module.autonomy_workflow_engine, "start_step", return_value=workflow) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows/workflow-1/steps/start",
                    json={"step_id": "step-1", "detail": "dispatch"},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["item"]["current_step_id"], "step-1")
        mocked.assert_called_once_with("workflow-1", step_id="step-1", detail="dispatch")

    def test_autonomy_workflows_complete_step_endpoint_records_verification(self) -> None:
        workflow = WorkflowRecord(
            workflow_id="workflow-1",
            goal="ship workflow engine",
            owner_agent="api",
            status="completed",
            steps=[
                WorkflowStepRecord(
                    step_id="step-1",
                    goal="Create workflow state machine",
                    owner_agent="planner",
                    status="completed",
                    verification_status="pass",
                    verification_checks=[
                        VerificationCheck(name="artifact_exists", status="pass", detail="workflow exists"),
                    ],
                )
            ],
        )
        with patch.object(api_module.autonomy_workflow_engine, "complete_step", return_value=workflow) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows/workflow-1/steps/step-1/complete",
                    json={
                        "verification_checks": [
                            {"name": "artifact_exists", "status": "pass", "detail": "workflow exists"}
                        ],
                        "output_artifacts": {"workflow": "runtime/state/autonomy_workflow_queue.json"},
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["item"]["status"], "completed")
        mocked.assert_called_once()

    def test_autonomy_tasks_enqueue_endpoint_queues_task(self) -> None:
        with patch.object(api_module.autonomy_task_queue, "enqueue") as mocked:
            mocked.return_value = AutonomyTaskRecord(
                task_id="task-1",
                idempotency_key="idem-1",
                goal="refresh tool registry",
                owner_agent="api",
                status="queued",
                risk_class="local_write",
                allowed_paths=["ecosystem/governance_layer/tool_registry"],
            )
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/tasks",
                    json={
                        "goal": "refresh tool registry",
                        "allowed_paths": ["ecosystem/governance_layer/tool_registry"],
                        "idempotency_key": "idem-1",
                    },
                )

        self.assertEqual(response.status_code, 200)
        payload = response.json()["item"]
        self.assertEqual(payload["task_id"], "task-1")
        self.assertEqual(payload["status"], "queued")
        mocked.assert_called_once_with(
            goal="refresh tool registry",
            owner_agent="api",
            run_id=None,
            trace_id=None,
            risk_class="local_write",
            allowed_paths=["ecosystem/governance_layer/tool_registry"],
            denied_paths=None,
            input_artifacts=None,
            rollback_tier="none",
            rollback_plan=None,
            replay_policy="skip",
            idempotency_key="idem-1",
        )

    def test_autonomy_tasks_enqueue_endpoint_rejects_empty_goal(self) -> None:
        with patch.object(api_module.autonomy_task_queue, "enqueue", side_effect=ValueError("goal is required")):
            with TestClient(api_module.app) as client:
                response = client.post("/autonomy/tasks", json={"goal": "   "})

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["detail"], "goal is required")

    def test_autonomy_tasks_transition_endpoint_updates_task(self) -> None:
        with patch.object(api_module.autonomy_task_queue, "transition") as mocked:
            mocked.return_value = AutonomyTaskRecord(
                task_id="task-1",
                idempotency_key="idem-1",
                goal="triage issue",
                owner_agent="api",
                status="planning",
                risk_class="local_write",
            )
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/tasks/task-1/transition",
                    json={"status": "planning", "detail": "assigned to planner"},
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["item"]["status"], "planning")
        mocked.assert_called_once_with("task-1", "planning", detail="assigned to planner")

    def test_autonomy_tasks_transition_endpoint_returns_404_for_missing_task(self) -> None:
        with patch.object(api_module.autonomy_task_queue, "transition", side_effect=KeyError("task-missing")):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/tasks/task-missing/transition",
                    json={"status": "planning"},
                )

        self.assertEqual(response.status_code, 404)
        self.assertIn("Task not found", response.json()["detail"])

    def test_autonomy_tasks_complete_endpoint_records_verification(self) -> None:
        with patch.object(api_module.autonomy_task_queue, "complete") as mocked:
            mocked.return_value = AutonomyTaskRecord(
                task_id="task-1",
                idempotency_key="idem-1",
                goal="write report",
                owner_agent="api",
                status="completed",
                risk_class="local_write",
                verification_status="pass",
                verification_checks=[
                    VerificationCheck(name="artifact_exists", status="pass", detail="report exists"),
                ],
            )
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/tasks/task-1/complete",
                    json={
                        "verification_checks": [
                            {"name": "artifact_exists", "status": "pass", "detail": "report exists"}
                        ],
                        "output_artifacts": {"report": "runtime/outputs/report.md"},
                    },
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["item"]["verification_status"], "pass")
        mocked.assert_called_once()
        args, kwargs = mocked.call_args
        self.assertEqual(args[0], "task-1")
        self.assertEqual(kwargs["verification_checks"][0].name, "artifact_exists")
        self.assertEqual(kwargs["verification_checks"][0].status, "pass")
        self.assertEqual(kwargs["output_artifacts"], {"report": "runtime/outputs/report.md"})

    def test_autonomy_tasks_complete_endpoint_rejects_missing_verification(self) -> None:
        with patch.object(
            api_module.autonomy_task_queue,
            "complete",
            side_effect=ValueError("verification_checks are required before completing an autonomy task"),
        ):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/tasks/task-1/complete",
                    json={"verification_checks": []},
                )

        self.assertEqual(response.status_code, 400)
        self.assertIn("verification_checks are required", response.json()["detail"])

    def test_autonomy_tasks_fail_endpoint_records_failure(self) -> None:
        with patch.object(api_module.autonomy_task_queue, "fail") as mocked:
            mocked.return_value = AutonomyTaskRecord(
                task_id="task-1",
                idempotency_key="idem-1",
                goal="run lab task",
                owner_agent="api",
                status="failed",
                risk_class="sandbox_write",
                failure_category="sandbox_unavailable",
                failure_detail="Docker daemon unavailable",
            )
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/tasks/task-1/fail",
                    json={"message": "Docker daemon unavailable", "error": "daemon offline"},
                )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["item"]["failure_category"], "sandbox_unavailable")
        mocked.assert_called_once_with("task-1", message="Docker daemon unavailable", error="daemon offline")

    def test_autonomy_run_endpoint_triggers_controller(self) -> None:
        mocked = AsyncMock(return_value={"status": "running", "message": "Autonomy cycle queued."})
        with patch.object(api_module.autonomy_controller, "trigger", new=mocked):
            with TestClient(api_module.app) as client:
                response = client.post("/autonomy/run", json={"goals": ["AI"], "allow_promotion": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "running")

    def test_runtime_preflight_endpoint_returns_report(self) -> None:
        with patch.object(api_module.preflight_manager, "run", return_value={"overall_status": "healthy"}):
            with TestClient(api_module.app) as client:
                response = client.get("/runtime/preflight")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["overall_status"], "healthy")

    def test_runtime_watchdog_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.runtime_watchdog, "snapshot", return_value={"status": "healthy"}):
            with TestClient(api_module.app) as client:
                response = client.get("/runtime/watchdog")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "healthy")

    def test_runtime_watchdog_run_endpoint_executes_tick(self) -> None:
        with patch.object(api_module.runtime_watchdog, "tick", return_value={"status": "healthy"}):
            with TestClient(api_module.app) as client:
                response = client.post("/runtime/watchdog/run")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "healthy")

    def test_runtime_debug_endpoint_returns_loaded_runtime_snapshot(self) -> None:
        mocked = {
            "status": "ok",
            "generated_at": "2026-04-11T00:00:00Z",
            "api": {"pid": 321, "build_id": "runtime-test123", "source_files": []},
            "runtime_service": {"status": "running", "supervisor_pid": 456},
            "gui_broker": {"status": "running", "available": True, "desktop_session_attached": False},
            "gui_window_probe": {"status": "completed", "window_count": 0, "desktop_session_attached": False},
        }
        with patch("apps.api._runtime_debug_payload", return_value=mocked):
            with TestClient(api_module.app) as client:
                response = client.get("/runtime/debug")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["api"]["build_id"], "runtime-test123")
        self.assertEqual(payload["runtime_service"]["supervisor_pid"], 456)
        self.assertFalse(payload["gui_window_probe"]["desktop_session_attached"])

    def test_runtime_policy_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.autonomy_controller, "policy_snapshot", return_value={"cooldown_until": None}):
            with TestClient(api_module.app) as client:
                response = client.get("/runtime/policy")
        self.assertEqual(response.status_code, 200)
        self.assertIn("cooldown_until", response.json())

    def test_runtime_reports_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.ops_reporter, "snapshot", return_value={"daily_overdue": False}):
            with TestClient(api_module.app) as client:
                response = client.get("/runtime/reports")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["daily_overdue"])

    def test_runtime_reports_run_endpoint_executes_reporter(self) -> None:
        with patch.object(api_module.ops_reporter, "tick", return_value={"daily_overdue": False}):
            with TestClient(api_module.app) as client:
                response = client.post("/runtime/reports/run")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["daily_overdue"])

    def test_retired_eval_routes_return_404(self) -> None:
        retired_routes = [
            ("GET", "/evals/capability/latest"),
            ("POST", "/evals/capability/run"),
            ("GET", "/evals/transcript/latest"),
            ("POST", "/evals/transcript/run"),
            ("GET", "/evals/autonomy-outcome/latest"),
            ("POST", "/evals/autonomy-outcome/run"),
            ("GET", "/evals/product-readiness/latest"),
            ("POST", "/evals/product-readiness/run"),
            ("GET", "/evals/office-flow-regression/latest"),
            ("POST", "/evals/office-flow-regression/run"),
            ("GET", "/evals/desktop-control-flow/latest"),
            ("POST", "/evals/desktop-control-flow/run"),
            ("GET", "/evals/soak/latest"),
            ("POST", "/evals/soak/run"),
            ("GET", "/evals/soak-proveout/latest"),
            ("POST", "/evals/soak-proveout/run"),
            ("GET", "/evals/software-interaction/latest"),
            ("POST", "/evals/software-interaction/run"),
        ]
        with TestClient(api_module.app) as client:
            for method, path in retired_routes:
                with self.subTest(method=method, path=path):
                    if method == "GET":
                        response = client.get(path)
                    else:
                        response = client.post(path, json={})
                    self.assertEqual(response.status_code, 404)

    def test_tools_registry_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.tool_adapter_registry, "snapshot", return_value={"overall_status": "pass"}):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/registry")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["overall_status"], "pass")

    def test_tools_registry_default_endpoint_writes_default_contracts(self) -> None:
        with patch.object(api_module.tool_adapter_registry, "write_default", return_value={"overall_status": "pass"}):
            with TestClient(api_module.app) as client:
                response = client.post("/tools/registry/default")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["overall_status"], "pass")

    def test_tools_execution_latest_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.tool_action_manager, "snapshot", return_value={"status": "completed"}):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/executions/latest")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "completed")

    def test_tools_confirmations_endpoint_returns_pending_items(self) -> None:
        with patch.object(api_module.tool_action_manager, "pending_confirmations", return_value={"count": 1, "items": []}):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/confirmations")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 1)

    def test_tools_gui_broker_endpoint_returns_snapshot(self) -> None:
        with patch.object(api_module.browser_automation_module, "gui_broker_snapshot", return_value={"status": "running", "available": True}):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/gui-broker")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])

    def test_tools_browser_automation_endpoint_returns_runtime_snapshot(self) -> None:
        with patch.object(
            api_module.browser_automation_module,
            "runtime_snapshot",
            return_value={"status": "available", "available": True, "browser_extension": {}, "browser_debug": {}, "gui_broker": {}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/browser-automation")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "available")

    def test_tools_connectors_endpoint_returns_runtime_snapshot(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "runtime_snapshot",
            return_value={"status": "partial", "available": True, "google_workspace": {}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/connectors")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "partial")

    def test_tools_research_self_evolution_endpoint_returns_runtime_snapshot(self) -> None:
        with patch.object(
            api_module.research_self_evolution_module,
            "runtime_snapshot",
            return_value={"status": "available", "available": True, "autonomy_state": {}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/research-self-evolution")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "available")

    def test_tools_execution_lab_endpoint_returns_runtime_snapshot(self) -> None:
        with patch.object(
            api_module.execution_lab_module,
            "runtime_snapshot",
            return_value={"status": "available", "available": True, "lab_runtime": {}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/execution-lab")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "available")

    def test_tools_lab_governance_endpoint_returns_404(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/tools/lab-governance")
        self.assertEqual(response.status_code, 404)

    def test_tools_memory_knowledge_endpoint_returns_runtime_snapshot(self) -> None:
        with patch.object(
            api_module.memory_knowledge_module,
            "runtime_snapshot",
            return_value={"status": "available", "available": True, "counters": {"document_count": 1}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/memory-knowledge")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["counters"]["document_count"], 1)

    def test_tools_control_plane_endpoint_returns_runtime_snapshot(self) -> None:
        with patch.object(
            api_module.control_plane_module,
            "runtime_snapshot",
            return_value={"status": "available", "available": True, "governance": {}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/tools/control-plane")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "available")

    def test_connectors_google_workspace_endpoint_returns_snapshot(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_snapshot",
            return_value={"overall_status": "partial", "connector_count": 2},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/connectors/google-workspace")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["overall_status"], "partial")

    def test_connectors_google_workspace_refresh_endpoint_executes_manager(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_refresh",
            return_value={"overall_status": "ready", "ready_count": 2},
        ):
            with TestClient(api_module.app) as client:
                response = client.post("/connectors/google-workspace/refresh")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["overall_status"], "ready")

    def test_connectors_google_workspace_oauth_start_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_start_oauth",
            return_value={"status": "pending_authorization", "connector": "google_drive"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/connectors/google-workspace/google_drive/oauth/start",
                    json={"redirect_uri": "http://localhost:8765/callback"},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "pending_authorization")
        mocked.assert_called_once_with("google_drive", redirect_uri="http://localhost:8765/callback")

    def test_connectors_google_workspace_oauth_start_endpoint_defaults_to_runtime_callback(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_start_oauth",
            return_value={"status": "pending_authorization", "connector": "google_drive"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/connectors/google-workspace/google_drive/oauth/start",
                    json={},
                )
        self.assertEqual(response.status_code, 200)
        mocked.assert_called_once_with(
            "google_drive",
            redirect_uri="http://127.0.0.1:8002/connectors/google-workspace/oauth/callback",
        )

    def test_connectors_google_workspace_oauth_exchange_endpoint_returns_payload(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_exchange_oauth_code",
            return_value={"status": "authorized", "connector": "google_drive"},
        ) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/connectors/google-workspace/google_drive/oauth/exchange",
                    json={"code": "auth-code", "state": "state-123", "timeout_seconds": 30},
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "authorized")
        mocked.assert_called_once_with(
            "google_drive",
            code="auth-code",
            state="state-123",
            redirect_uri=None,
            timeout_seconds=30,
        )

    def test_connectors_google_workspace_oauth_exchange_endpoint_maps_runtime_error(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_exchange_oauth_code",
            side_effect=RuntimeError("OAuth session state is missing or expired."),
        ):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/connectors/google-workspace/google_drive/oauth/exchange",
                    json={"code": "auth-code", "state": "state-123"},
                )
        self.assertEqual(response.status_code, 400)
        self.assertIn("missing or expired", response.json()["detail"])

    def test_connectors_google_workspace_oauth_callback_auto_exchanges_from_state(self) -> None:
        with patch.object(
            api_module.connectors_module,
            "google_workspace_oauth_session",
            return_value={
                "connector_name": "google_drive",
                "redirect_uri": "http://127.0.0.1:8002/connectors/google-workspace/oauth/callback",
            },
        ) as session_mock, patch.object(
            api_module.connectors_module,
            "google_workspace_exchange_oauth_code",
            return_value={
                "status": "authorized",
                "connector": "google_drive",
                "token_paths": [
                    "runtime/state/connectors/google_workspace/drive_token.json",
                    "runtime/state/connectors/google_workspace/gmail_token.json",
                    "runtime/state/connectors/google_workspace/calendar_token.json",
                ],
            },
        ) as exchange_mock:
            with TestClient(api_module.app) as client:
                response = client.get(
                    "/connectors/google-workspace/oauth/callback",
                    params={"code": "auth-code", "state": "state-123"},
                )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Google OAuth completed", response.text)
        session_mock.assert_called_once_with("state-123")
        exchange_mock.assert_called_once_with(
            "google_drive",
            code="auth-code",
            state="state-123",
            redirect_uri="http://127.0.0.1:8002/connectors/google-workspace/oauth/callback",
            timeout_seconds=30,
        )

    def test_tools_execute_endpoint_executes_tool_action(self) -> None:
        with patch.object(api_module.tool_action_manager, "execute", return_value={"status": "awaiting_confirmation", "confirmation_token": "confirm-1"}) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/tools/execute",
                    json={
                        "adapter_name": "web_browser",
                        "action": "fetch",
                        "target": "https://example.com",
                    },
                )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "awaiting_confirmation")
        mocked.assert_called_once()

    def test_governance_canary_endpoint_returns_snapshot(self) -> None:
        with patch.object(
            api_module.control_plane_module,
            "governance_snapshot",
            return_value={"canary": {"status": "active"}},
        ):
            with TestClient(api_module.app) as client:
                response = client.get("/governance/canary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "active")

    # ------------------------------------------------------------------ #
    # knowledge endpoints                                                   #
    # ------------------------------------------------------------------ #

    def test_knowledge_status_endpoint_returns_summary(self) -> None:
        mocked_status = {
            "root": "/runtime/data/knowledge",
            "documents": 100,
            "zones": {"local.references": 10, "external_brain.core_knowledge": 5},
        }
        with patch("apps.api.KnowledgeBase") as MockKB:
            MockKB.return_value.status.return_value = mocked_status
            with TestClient(api_module.app) as client:
                response = client.get("/knowledge/status")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["documents"], 100)
        self.assertIn("zones", payload)

    def test_knowledge_search_endpoint_returns_hits(self) -> None:
        from ecosystem.domains.memory.library import LibraryDocument

        fake_hit = LibraryDocument(
            path="local:references/core_runtime_system.md",
            zone="local.references",
            source="local",
            score=0.91,
            text="orchestrator intent routing",
            metadata={},
        )
        with patch("apps.api.KnowledgeBase") as MockKB:
            MockKB.return_value.search.return_value = [fake_hit]
            with TestClient(api_module.app) as client:
                response = client.get("/knowledge/search", params={"query": "orchestrator intent routing"})
        self.assertEqual(response.status_code, 200)
        hits = response.json()
        self.assertIsInstance(hits, list)
        self.assertEqual(hits[0]["path"], "local:references/core_runtime_system.md")
        self.assertAlmostEqual(hits[0]["score"], 0.91, places=2)

    def test_knowledge_search_endpoint_rejects_short_query(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/knowledge/search", params={"query": "ab"})
        self.assertEqual(response.status_code, 422)

    # ------------------------------------------------------------------ #
    # office drive-summary endpoint                                         #
    # ------------------------------------------------------------------ #

    def test_office_drive_summary_endpoint_returns_payload(self) -> None:
        mocked_result = {"status": "ok", "files": []}
        with patch.object(api_module.office_assistant_module, "drive_summary", return_value=mocked_result):
            with TestClient(api_module.app) as client:
                response = client.post("/office/drive-summary", json={"query": "architecture docs"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    # ------------------------------------------------------------------ #
    # chat events endpoint                                                  #
    # ------------------------------------------------------------------ #

    def test_chat_events_endpoint_returns_items_list(self) -> None:
        fake_events = [{"event_type": "turn_completed", "session_id": "s1", "created_at": "2026-04-22T00:00:00Z"}]
        with patch("apps.api._recent_chat_events", return_value=fake_events):
            with TestClient(api_module.app) as client:
                response = client.get("/chat/events", params={"limit": 10})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("generated_at", payload)
        self.assertIn("items", payload)
        self.assertEqual(len(payload["items"]), 1)

    def test_recent_chat_events_promotes_payload_session_id_to_top_level(self) -> None:
        raw_events = [
            {
                "kind": "progress",
                "step": "ACTION_ROUTER",
                "ts": "2026-05-03T00:00:00+00:00",
                "payload": {"session_id": "operator-a", "action_surface": "web"},
            },
            {
                "kind": "progress",
                "step": "ACTION_ROUTER",
                "ts": "2026-05-03T00:00:01+00:00",
                "payload": {"session_id": "operator-b", "action_surface": "office"},
            },
        ]

        with patch("apps.api.read_recent_events", return_value=raw_events):
            items = api_module._recent_chat_events(limit=10, session_id="operator-a")

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["session_id"], "operator-a")
        self.assertEqual(items[0]["payload"]["session_id"], "operator-a")

    def test_chat_events_endpoint_rejects_limit_over_100(self) -> None:
        with TestClient(api_module.app) as client:
            response = client.get("/chat/events", params={"limit": 200})
        self.assertEqual(response.status_code, 422)

    # ------------------------------------------------------------------ #
    # workflow step transition & fail endpoints                             #
    # ------------------------------------------------------------------ #

    def test_autonomy_workflows_transition_step_endpoint_updates_status(self) -> None:
        workflow = WorkflowRecord(
            workflow_id="wf-trans-1",
            goal="transition step test",
            owner_agent="api",
            status="running",
            steps=[
                WorkflowStepRecord(
                    step_id="step-1",
                    goal="do the thing",
                    owner_agent="planner",
                    status="running",
                )
            ],
        )
        with patch.object(api_module.autonomy_workflow_engine, "transition_step", return_value=workflow) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows/wf-trans-1/steps/step-1/transition",
                    json={"status": "completed", "detail": "step finished cleanly"},
                )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("item", payload)
        self.assertEqual(payload["item"]["workflow_id"], "wf-trans-1")
        mocked.assert_called_once_with("wf-trans-1", "step-1", status="completed", detail="step finished cleanly")

    def test_autonomy_workflows_transition_step_endpoint_returns_404_when_missing(self) -> None:
        with patch.object(
            api_module.autonomy_workflow_engine,
            "transition_step",
            side_effect=KeyError("wf-missing"),
        ):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows/wf-missing/steps/step-1/transition",
                    json={"status": "completed"},
                )
        self.assertEqual(response.status_code, 404)

    def test_autonomy_workflows_fail_step_endpoint_records_failure(self) -> None:
        workflow = WorkflowRecord(
            workflow_id="wf-fail-1",
            goal="fail step test",
            owner_agent="api",
            status="failed",
            steps=[
                WorkflowStepRecord(
                    step_id="step-1",
                    goal="do the thing",
                    owner_agent="planner",
                    status="failed",
                    failure_category="execution_error",
                    failure_detail="timeout exceeded",
                )
            ],
        )
        with patch.object(api_module.autonomy_workflow_engine, "fail_step", return_value=workflow) as mocked:
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows/wf-fail-1/steps/step-1/fail",
                    json={"message": "timeout exceeded", "error": "TimeoutError"},
                )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("item", payload)
        self.assertEqual(payload["item"]["status"], "failed")
        mocked.assert_called_once_with("wf-fail-1", "step-1", message="timeout exceeded", error="TimeoutError")

    def test_autonomy_workflows_fail_step_endpoint_returns_404_when_missing(self) -> None:
        with patch.object(
            api_module.autonomy_workflow_engine,
            "fail_step",
            side_effect=KeyError("wf-missing"),
        ):
            with TestClient(api_module.app) as client:
                response = client.post(
                    "/autonomy/workflows/wf-missing/steps/step-1/fail",
                    json={"message": "something broke"},
                )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
