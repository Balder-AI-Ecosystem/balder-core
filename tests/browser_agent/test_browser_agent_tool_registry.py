from __future__ import annotations

import shutil
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control.browser_agent.tool_registry import (
    BROWSER_AGENT_ACTIONS,
    browser_action_descriptor,
    browser_action_risk_class,
    browser_tool_registry_snapshot,
)
from ecosystem.governance_layer.tool_registry import ToolAdapterRegistry


class BrowserAgentToolRegistryTests(unittest.TestCase):
    def test_browser_action_vocabulary_contains_browser_use_core_actions(self) -> None:
        required = {
            "search",
            "navigate",
            "click",
            "input",
            "upload_file",
            "scroll",
            "find_text",
            "send_keys",
            "evaluate_js",
            "switch_tab",
            "close_tab",
            "extract",
            "screenshot",
            "dropdown_options",
            "select_dropdown",
            "done",
        }
        self.assertTrue(required.issubset(set(BROWSER_AGENT_ACTIONS)))

    def test_browser_action_descriptors_have_schema_and_risk(self) -> None:
        click = browser_action_descriptor("click")
        self.assertEqual(click.name, "browser_agent.click")
        self.assertEqual(click.risk_class, "external_side_effect")
        self.assertIn("semantic_target", click.action_schema)

        extract = browser_action_descriptor("extract")
        self.assertEqual(extract.risk_class, "read_only")

        input_action = browser_action_descriptor("input")
        self.assertTrue(input_action.has_sensitive_data)
        self.assertEqual(browser_action_risk_class("input"), "local_write")
        self.assertEqual(input_action.allowed_domains, [])

    def test_browser_tool_registry_snapshot_serializes_all_actions(self) -> None:
        snapshot = browser_tool_registry_snapshot()
        self.assertEqual(snapshot["tool_count"], len(BROWSER_AGENT_ACTIONS))
        names = {item["name"] for item in snapshot["items"]}
        self.assertIn("browser_agent.navigate", names)
        self.assertIn("browser_agent.done", names)

    def test_governance_registry_exposes_browser_agent_action_contracts(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"browser_tool_registry_{uuid.uuid4().hex}"
        try:
            registry = ToolAdapterRegistry(state_dir=state_dir)
            payload = registry.write_default()

            self.assertEqual(payload["overall_status"], "pass")
            items = {item["name"]: item for item in payload["items"]}
            browser_agent = items["browser_agent"]
            self.assertEqual(browser_agent["version"], "0.2")
            self.assertTrue(browser_agent["confirmation_required"])
            self.assertTrue(browser_agent["dry_run_supported"])
            self.assertIn("navigate", browser_agent["capabilities"])
            self.assertIn("select_dropdown", browser_agent["capabilities"])

            manifests = {item["module_name"]: item for item in payload["manifests"]}
            capability_names = {
                item["name"] for item in manifests["browser_agent"]["capabilities"]
            }
            self.assertIn("browser_agent.navigate", capability_names)
            self.assertIn("browser_agent.done", capability_names)
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
