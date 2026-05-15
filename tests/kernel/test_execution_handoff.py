import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ecosystem.kernel.execution_handoff import (
    build_browser_fetch_request,
    build_browser_open_url_request,
    execute_browser_fetch_async,
    execute_browser_session_tool_action_async,
    execute_browser_session_tool_action_sync,
    execute_memory_recall_async,
    execute_navigation_memory_skill_async,
    build_execution_lab_module,
    execute_browser_open_url_async,
    execute_browser_tool_action_async,
    execute_lab_tool_action_async,
    execution_lab_module_manifest,
    execution_lab_runtime_snapshot,
)
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest


class ExecutionHandoffTests(unittest.IsolatedAsyncioTestCase):
    def test_build_execution_lab_module_forwards_tool_manager(self) -> None:
        tool_manager = SimpleNamespace()

        module = build_execution_lab_module(tool_manager=tool_manager)

        self.assertIs(module._tool_manager, tool_manager)

    def test_build_browser_open_url_request_returns_standard_browser_request(self) -> None:
        request = build_browser_open_url_request("https://example.com", timeout_seconds=15)

        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")
        self.assertEqual(request.target, "https://example.com")
        self.assertEqual(request.timeout_seconds, 15)

    def test_build_browser_fetch_request_returns_standard_browser_request(self) -> None:
        request = build_browser_fetch_request("https://example.com/news", timeout_seconds=25)

        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "fetch")
        self.assertEqual(request.target, "https://example.com/news")
        self.assertEqual(request.timeout_seconds, 25)

    async def test_execute_lab_tool_action_async_uses_injected_module(self) -> None:
        request = ToolActionRequest(adapter_name="web_browser", action="open_url", target="https://example.com")
        module = SimpleNamespace(
            execute_tool_action_async=AsyncMock(return_value={"status": "completed", "detail": "ok"})
        )

        payload = await execute_lab_tool_action_async(request, execution_module=module)

        self.assertEqual(payload["status"], "completed")
        module.execute_tool_action_async.assert_awaited_once_with(request)

    async def test_execute_lab_tool_action_async_builds_module_when_missing(self) -> None:
        request = ToolActionRequest(adapter_name="web_browser", action="open_url", target="https://example.com")
        module = SimpleNamespace(
            execute_tool_action_async=AsyncMock(return_value={"status": "completed", "detail": "ok"})
        )

        with patch(
            "ecosystem.kernel.execution_handoff.build_execution_lab_module",
            return_value=module,
        ) as builder:
            payload = await execute_lab_tool_action_async(
                request,
                state_dir=SimpleNamespace(),
                outputs_dir=SimpleNamespace(),
            )

        self.assertEqual(payload["detail"], "ok")
        self.assertEqual(builder.call_count, 1)

    async def test_execute_browser_open_url_async_builds_standard_request(self) -> None:
        with patch(
            "ecosystem.kernel.execution_handoff.execute_browser_tool_action_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "opened"}),
        ) as execute_browser_tool_action_async_mock:
            payload = await execute_browser_open_url_async(
                "https://example.com",
                timeout_seconds=12,
                state_dir=SimpleNamespace(),
                outputs_dir=SimpleNamespace(),
            )

        self.assertEqual(payload["status"], "completed")
        request = execute_browser_tool_action_async_mock.await_args.args[0]
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")
        self.assertEqual(request.target, "https://example.com")
        self.assertEqual(request.timeout_seconds, 12)

    async def test_execute_browser_fetch_async_builds_standard_request(self) -> None:
        with patch(
            "ecosystem.kernel.execution_handoff.execute_browser_tool_action_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "fetched"}),
        ) as execute_browser_tool_action_async_mock:
            payload = await execute_browser_fetch_async(
                "https://example.com/news",
                timeout_seconds=18,
                state_dir=SimpleNamespace(),
                outputs_dir=SimpleNamespace(),
            )

        self.assertEqual(payload["status"], "completed")
        request = execute_browser_tool_action_async_mock.await_args.args[0]
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "fetch")
        self.assertEqual(request.target, "https://example.com/news")
        self.assertEqual(request.timeout_seconds, 18)

    async def test_execute_browser_tool_action_async_prefers_external_skill_repo(self) -> None:
        request = ToolActionRequest(adapter_name="web_browser", action="open_url", target="https://example.com")

        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_web_browser_skill",
            return_value={
                "status": "completed",
                "detail": "Executed via skill repo",
                "evidence": {"source": "https://example.com"},
            },
        ) as external_runner, patch(
            "ecosystem.kernel.execution_handoff.execute_lab_tool_action_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "local"}),
        ) as local_runner:
            payload = await execute_browser_tool_action_async(request, session_id="session-1")

        self.assertEqual(payload["detail"], "Executed via skill repo")
        self.assertEqual(payload["output"]["evidence"]["source"], "https://example.com")
        external_runner.assert_called_once()
        local_runner.assert_not_awaited()

    async def test_execute_browser_tool_action_async_falls_back_when_external_skill_fails(self) -> None:
        request = ToolActionRequest(adapter_name="web_browser", action="open_url", target="https://example.com")

        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_web_browser_skill",
            side_effect=ConnectionRefusedError("external skill service refused connection"),
        ) as external_runner, patch(
            "ecosystem.kernel.execution_handoff.execute_lab_tool_action_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "local fetch ok"}),
        ) as local_runner:
            payload = await execute_browser_tool_action_async(request, session_id="session-1")

        self.assertEqual(payload["detail"], "local fetch ok")
        external_runner.assert_called_once()
        local_runner.assert_awaited_once()

    async def test_execute_browser_fetch_uses_local_executor_first(self) -> None:
        request = ToolActionRequest(adapter_name="web_browser", action="fetch", target="https://example.com")

        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_web_browser_skill",
            side_effect=AssertionError("fetch should not call external skill service"),
        ) as external_runner, patch(
            "ecosystem.kernel.execution_handoff.execute_lab_tool_action_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "local fetch ok"}),
        ) as local_runner:
            payload = await execute_browser_tool_action_async(request, session_id="session-1")

        self.assertEqual(payload["detail"], "local fetch ok")
        external_runner.assert_not_called()
        local_runner.assert_awaited_once()

    async def test_execute_browser_session_tool_action_async_prefers_external_skill_repo(self) -> None:
        request = ToolActionRequest(adapter_name="browser_session", action="observe_page", target="https://example.com")

        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
            return_value={
                "status": "completed",
                "detail": "Observed via skill repo",
                "evidence": {"target": "https://example.com"},
            },
        ) as external_runner, patch(
            "ecosystem.kernel.execution_handoff.execute_lab_tool_action_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "local"}),
        ) as local_runner:
            payload = await execute_browser_session_tool_action_async(request, session_id="session-2")

        self.assertEqual(payload["detail"], "Observed via skill repo")
        self.assertEqual(payload["output"]["evidence"]["target"], "https://example.com")
        external_runner.assert_called_once()
        local_runner.assert_not_awaited()

    def test_execute_browser_session_tool_action_sync_prefers_external_skill_repo(self) -> None:
        request = ToolActionRequest(adapter_name="browser_session", action="observe_page", target="https://example.com")
        tool_manager = SimpleNamespace(execute=lambda _request: {"status": "completed", "detail": "local"})

        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
            return_value={
                "status": "completed",
                "detail": "Observed via skill repo",
                "evidence": {"target": "https://example.com"},
            },
        ) as external_runner:
            payload = execute_browser_session_tool_action_sync(request, tool_manager=tool_manager)

        self.assertEqual(payload["detail"], "Observed via skill repo")
        self.assertEqual(payload["output"]["evidence"]["target"], "https://example.com")
        external_runner.assert_called_once()

    async def test_execute_memory_recall_async_prefers_external_skill_repo(self) -> None:
        kb = SimpleNamespace(last_query_plan={}, knowledge_conflict_score=0.0, last_grounding_contract={})

        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_memory_recall_skill",
            return_value={
                "status": "completed",
                "detail": "Recovered 1 memory hits.",
                "context": "knowledge context",
                "hits": [
                    {
                        "path": "docs/example.md",
                        "zone": "local.references",
                        "source": "local",
                        "score": 0.91,
                        "text": "module boundary note",
                        "metadata": {"title": "Example"},
                        "lane": "procedural",
                        "canonical_zone": "procedural.references",
                    }
                ],
                "primary_lane": "procedural",
                "knowledge_conflict_score": 0.15,
                "grounding_contract": {"status": "grounded"},
            },
        ) as external_runner:
            payload = await execute_memory_recall_async("module boundary", kb=kb, session_id="session-3")

        assert payload is not None
        self.assertEqual(payload["context"], "knowledge context")
        self.assertEqual(payload["hits"][0].path, "docs/example.md")
        self.assertEqual(payload["hits"][0].lane, "procedural")
        self.assertEqual(kb.last_query_plan["primary_lane"], "procedural")
        self.assertEqual(kb.knowledge_conflict_score, 0.15)
        self.assertEqual(kb.last_grounding_contract["status"], "grounded")
        external_runner.assert_called_once()

    async def test_execute_navigation_memory_skill_async_prefers_external_skill_repo(self) -> None:
        with patch(
            "ecosystem.kernel.execution_handoff._execute_external_navigation_memory_skill",
            return_value={
                "status": "completed",
                "detail": "Navigation destination created.",
                "navigation_memory": {
                    "operation": "created",
                    "destination": {"id": "hhpanda", "target": "https://hhpanda.st/"},
                    "path": "runtime/data/external_brain/user/navigation/destinations.json",
                },
            },
        ) as external_runner:
            payload = await execute_navigation_memory_skill_async(
                operation="save_navigation_destination",
                parameters={"title": "hhpanda", "target": "https://hhpanda.st/"},
                session_id="session-4",
            )

        assert payload is not None
        self.assertEqual(payload["navigation_memory"]["operation"], "created")
        self.assertEqual(payload["navigation_memory"]["destination"]["id"], "hhpanda")
        external_runner.assert_called_once()

    def test_execution_lab_runtime_snapshot_uses_injected_module(self) -> None:
        module = SimpleNamespace(runtime_snapshot=lambda: {"status": "available", "available": True})

        payload = execution_lab_runtime_snapshot(execution_module=module)

        self.assertEqual(payload["status"], "available")

    def test_execution_lab_module_manifest_uses_injected_module(self) -> None:
        module = SimpleNamespace(module_manifest=lambda: {"module_name": "execution_lab"})

        payload = execution_lab_module_manifest(execution_module=module)

        self.assertEqual(payload["module_name"], "execution_lab")


if __name__ == "__main__":
    unittest.main()
