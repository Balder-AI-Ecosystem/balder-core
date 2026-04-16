import unittest
from types import SimpleNamespace

from ecosystem.execution import ExecutionLabModule, ToolActionRequest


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


if __name__ == "__main__":
    unittest.main()
