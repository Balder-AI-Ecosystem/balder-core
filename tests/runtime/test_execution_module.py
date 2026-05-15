import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.skills.execution_lab import ExecutionLabModule


class _FakeToolManager:
    def __init__(self) -> None:
        self.requests: list[ToolActionRequest] = []
        self.contracts = {
            "web_browser.fetch": SimpleNamespace(enabled=True),
            "gmail.list_labels": SimpleNamespace(enabled=False),
        }

    def execute(self, request: ToolActionRequest) -> dict:
        self.requests.append(request)
        return {
            "status": "completed",
            "detail": f"Executed {request.adapter_name}.{request.action}",
            "output": {"target": request.target},
        }


class _FakeLabRuntimeInspector:
    def inspect(self, *, requested_mode: str, docker_image: str):
        return (
            SimpleNamespace(
                requested_mode=requested_mode,
                effective_mode="subprocess",
                supports_self_mutation=False,
                reason="subprocess_ready",
            ),
            "runtime/state/lab_runtime.json",
        )


class ExecutionLabModuleTests(unittest.IsolatedAsyncioTestCase):
    def test_module_manifest_is_valid(self) -> None:
        module = ExecutionLabModule(
            tool_manager=_FakeToolManager(),
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "execution_lab")
        self.assertIn("execution_lab.execute_tool_action", manifest.capability_names())
        self.assertIn("execution_lab.run_lab_goal", manifest.task_types)

    async def test_execute_tool_action_async_delegates_to_tool_manager(self) -> None:
        tool_manager = _FakeToolManager()
        module = ExecutionLabModule(
            tool_manager=tool_manager,
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )

        request = ToolActionRequest(
            adapter_name="web_browser",
            action="fetch",
            target="https://example.com",
        )
        result = await module.execute_tool_action_async(request)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(tool_manager.requests), 1)
        self.assertEqual(tool_manager.requests[0].adapter_name, "web_browser")
        self.assertEqual(tool_manager.requests[0].action, "fetch")

    async def test_execute_tool_action_async_prefers_service_skill_when_available(self) -> None:
        tool_manager = _FakeToolManager()
        module = ExecutionLabModule(
            tool_manager=tool_manager,
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )
        request = ToolActionRequest(
            adapter_name="web_browser",
            action="fetch",
            target="https://example.com",
        )

        with patch(
            "ecosystem.skills.execution_lab.execute_service_tool",
            new=AsyncMock(
                return_value={
                    "status": "completed",
                    "detail": "Executed remotely",
                    "output": {"target": "https://example.com"},
                }
            ),
        ):
            result = await module.execute_tool_action_async(request)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["detail"], "Executed remotely")
        self.assertEqual(len(tool_manager.requests), 0)

    async def test_execute_tool_action_async_falls_back_to_local_when_service_fails(self) -> None:
        tool_manager = _FakeToolManager()
        module = ExecutionLabModule(
            tool_manager=tool_manager,
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )
        request = ToolActionRequest(
            adapter_name="web_browser",
            action="fetch",
            target="https://example.com",
        )

        with patch(
            "ecosystem.skills.execution_lab.execute_service_tool",
            new=AsyncMock(return_value=None),
        ):
            result = await module.execute_tool_action_async(request)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(tool_manager.requests), 1)

    def test_health_snapshot_reports_enabled_contracts_and_runtime_state(self) -> None:
        module = ExecutionLabModule(
            tool_manager=_FakeToolManager(),
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )

        snapshot = module.health_snapshot()

        self.assertEqual(snapshot.validate(), [])
        self.assertEqual(snapshot.status, "available")
        self.assertTrue(snapshot.available)
        self.assertEqual(snapshot.counters["contract_count"], 2)
        self.assertEqual(snapshot.counters["enabled_contract_count"], 1)
        self.assertEqual(snapshot.evidence["lab_runtime_path"], "runtime/state/lab_runtime.json")
        self.assertEqual(snapshot.evidence["lab_runtime"]["effective_mode"], "subprocess")

    def test_health_snapshot_prefers_service_health_when_available(self) -> None:
        module = ExecutionLabModule(
            tool_manager=_FakeToolManager(),
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )
        with patch(
            "ecosystem.skills.execution_lab.healthcheck_service_skill_sync",
            return_value={
                "status": "available",
                "available": True,
                "updated_at": "2026-04-19T01:00:00Z",
                "detail": "service ready",
                "counters": {"contract_count": 9},
                "evidence": {"service_mode": True},
            },
        ):
            snapshot = module.health_snapshot()

        self.assertEqual(snapshot.status, "available")
        self.assertTrue(snapshot.available)
        self.assertEqual(snapshot.detail, "service ready")
        self.assertTrue(snapshot.evidence["service_mode"])

    def test_runtime_snapshot_aligns_with_health_and_tool_latest(self) -> None:
        class _SnapToolManager(_FakeToolManager):
            def snapshot(self) -> dict:
                return {
                    "status": "completed",
                    "updated_at": "2026-04-18T12:00:00Z",
                    "detail": "ok",
                    "path": "/tmp/latest.json",
                    "adapter_name": "web_browser",
                    "action": "fetch",
                }

        module = ExecutionLabModule(
            tool_manager=_SnapToolManager(),
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )

        payload = module.runtime_snapshot()

        self.assertEqual(payload["status"], "available")
        self.assertTrue(payload["available"])
        self.assertEqual(payload["counters"]["contract_count"], 2)
        self.assertEqual(payload["lab_runtime"]["effective_mode"], "subprocess")
        self.assertEqual(payload["latest_tool_execution"]["status"], "completed")
        self.assertEqual(payload["latest_tool_execution"]["adapter_name"], "web_browser")

    def test_runtime_snapshot_prefers_service_payload_when_available(self) -> None:
        module = ExecutionLabModule(
            tool_manager=_FakeToolManager(),
            lab_runtime_inspector=_FakeLabRuntimeInspector(),
        )
        with patch(
            "ecosystem.skills.execution_lab.execute_service_tool_sync",
            return_value={
                "updated_at": "2026-04-19T01:05:00Z",
                "status": "available",
                "available": True,
                "detail": "remote runtime snapshot",
                "counters": {"contract_count": 9},
                "lab_runtime": {"effective_mode": "service"},
                "lab_runtime_path": "remote/runtime.json",
                "latest_tool_execution": {"status": "completed", "adapter_name": "web_browser"},
            },
        ):
            payload = module.runtime_snapshot()

        self.assertEqual(payload["status"], "available")
        self.assertEqual(payload["detail"], "remote runtime snapshot")
        self.assertEqual(payload["lab_runtime"]["effective_mode"], "service")
        self.assertEqual(payload["lab_runtime_path"], "remote/runtime.json")


if __name__ == "__main__":
    unittest.main()
