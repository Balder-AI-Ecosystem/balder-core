import unittest

from ecosystem.contracts import TaskRequest
from ecosystem.governance_layer.tool_registry import ModuleManifestRegistry, ToolAdapterRegistry


class ModuleManifestRegistryTests(unittest.TestCase):
    def test_resolve_capability_returns_manifest_and_descriptor(self) -> None:
        registry = ModuleManifestRegistry(tool_registry=ToolAdapterRegistry())

        resolved = registry.resolve_capability("web_browser.fetch")

        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved["module_manifest"].module_name, "web_browser")
        self.assertEqual(resolved["module_manifest"].owner, "browser-automation")
        self.assertEqual(resolved["capability_descriptor"].name, "web_browser.fetch")

    def test_resolve_task_request_uses_shared_task_request_contract(self) -> None:
        registry = ModuleManifestRegistry(tool_registry=ToolAdapterRegistry())
        request = TaskRequest(
            task_id="task-1",
            task_type="gmail.list_labels",
            capability="gmail.list_labels",
            risk_class="read_only",
        )

        resolved = registry.resolve_task_request(request)

        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved["module_manifest"].module_name, "gmail")
        self.assertEqual(resolved["capability_descriptor"].name, "gmail.list_labels")

    def test_snapshot_reports_module_and_capability_inventory(self) -> None:
        registry = ModuleManifestRegistry(tool_registry=ToolAdapterRegistry())

        payload = registry.snapshot()

        self.assertGreaterEqual(payload["module_count"], 4)
        self.assertGreater(payload["capability_count"], payload["module_count"])
        self.assertTrue(any(item["module_name"] == "browser_session" for item in payload["items"]))

    def test_resolve_browser_agent_capability(self) -> None:
        registry = ModuleManifestRegistry(tool_registry=ToolAdapterRegistry())

        resolved = registry.resolve_capability("browser_agent.build_page_state")

        self.assertIsNotNone(resolved)
        assert resolved is not None
        self.assertEqual(resolved["module_manifest"].module_name, "browser_agent")
        self.assertEqual(resolved["capability_descriptor"].name, "browser_agent.build_page_state")


if __name__ == "__main__":
    unittest.main()
