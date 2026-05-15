import shutil
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.governance_layer.tool_registry import ToolAdapterContract, ToolAdapterRegistry


class ToolAdapterRegistryTests(unittest.TestCase):
    def test_default_registry_passes_and_persists_contracts(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"tool_registry_{uuid.uuid4().hex}"
        try:
            registry = ToolAdapterRegistry(state_dir=state_dir)

            payload = registry.write_default()

            self.assertEqual(payload["overall_status"], "pass")
            self.assertGreaterEqual(payload["contract_count"], 4)
            self.assertEqual(payload["module_count"], payload["contract_count"])
            self.assertGreater(payload["capability_count"], payload["contract_count"])
            names = {item["name"]: item for item in payload["items"]}
            manifests = {item["module_name"]: item for item in payload["manifests"]}
            self.assertEqual(names["web_browser"]["status"], "available")
            self.assertTrue(names["web_browser"]["enabled"])
            self.assertEqual(names["gui"]["status"], "available")
            self.assertTrue(names["gui"]["enabled"])
            self.assertIn("open_path", names["gui"]["capabilities"])
            self.assertIn("terminate_process", names["gui"]["capabilities"])
            self.assertIn("browser_agent", names)
            self.assertIn("navigate", names["browser_agent"]["capabilities"])
            self.assertIn("extract", names["browser_agent"]["capabilities"])
            self.assertEqual(manifests["web_browser"]["owner"], "browser-automation")
            self.assertEqual(manifests["browser_agent"]["owner"], "browser-automation")
            web_capabilities = {item["name"] for item in manifests["web_browser"]["capabilities"]}
            self.assertIn("web_browser.fetch", web_capabilities)
            browser_agent_capabilities = {
                item["name"] for item in manifests["browser_agent"]["capabilities"]
            }
            self.assertIn("browser_agent.navigate", browser_agent_capabilities)
            self.assertIn("browser_agent.done", browser_agent_capabilities)
            self.assertTrue((state_dir / "latest_tool_adapter_registry.json").exists())
            self.assertEqual(registry.snapshot()["overall_status"], "pass")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_enabled_external_adapter_requires_confirmation_and_dry_run(self) -> None:
        registry = ToolAdapterRegistry()
        contract = ToolAdapterContract(
            name="unsafe_external",
            version="test",
            enabled=True,
            status="available",
            capabilities=["send"],
            risk_class="external_side_effect",
            dry_run_supported=False,
            confirmation_required=False,
            input_schema={"message": "string"},
            output_schema={"status": "string"},
        )

        validation = registry.validate([contract])

        self.assertEqual(validation["overall_status"], "blocked")
        self.assertIn("external_adapter_without_confirmation:unsafe_external", validation["issues"])
        self.assertIn("external_adapter_without_dry_run:unsafe_external", validation["issues"])

    def test_default_registry_enables_google_workspace_connectors_when_ready(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"tool_registry_{uuid.uuid4().hex}"
        try:
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail"}', encoding="utf-8")
            registry = ToolAdapterRegistry(state_dir=state_dir)

            payload = registry.write_default()

            names = {item["name"]: item for item in payload["items"]}
            manifests = {item["module_name"]: item for item in payload["manifests"]}
            self.assertTrue(names["google_drive"]["enabled"])
            self.assertEqual(names["google_drive"]["status"], "available")
            self.assertTrue(names["gmail"]["enabled"])
            self.assertEqual(names["gmail"]["status"], "available")
            self.assertEqual(manifests["google_drive"]["owner"], "connectors")
            self.assertEqual(manifests["gmail"]["owner"], "connectors")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
