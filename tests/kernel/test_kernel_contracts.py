import unittest

from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest, TaskRequest, TaskResult


class KernelContractTests(unittest.TestCase):
    def test_valid_task_request_and_result_have_no_validation_issues(self) -> None:
        request = TaskRequest(
            task_id="task-1",
            task_type="web_browser.fetch",
            capability="web_browser.fetch",
            target="https://example.com",
            parameters={"query": "hello"},
            risk_class="external_side_effect",
            dry_run=True,
        )
        result = TaskResult(
            task_id="task-1",
            status="preview",
            detail="Dry run preview only.",
            module_name="web_browser",
            capability="web_browser.fetch",
            artifacts={"preview": {"target": "https://example.com"}},
        )
        health = HealthSnapshot(
            status="available",
            available=True,
            updated_at="2026-04-12T00:00:00Z",
            detail="Ready.",
        )

        self.assertEqual(request.validate(), [])
        self.assertEqual(result.validate(), [])
        self.assertEqual(health.validate(), [])
        self.assertEqual(request.as_dict()["capability"], "web_browser.fetch")
        self.assertEqual(result.as_dict()["status"], "preview")

    def test_module_manifest_detects_capability_prefix_and_risk_issues(self) -> None:
        manifest = ModuleManifest(
            module_name="browser_session",
            module_version="1.0",
            enabled=True,
            owner="browser-automation",
            capabilities=[
                CapabilityDescriptor(
                    name="gui.click_point",
                    risk_class="unknown_risk",
                    timeout_seconds=0,
                    input_schema={},
                    output_schema={},
                    failure_categories=["timeout", "mystery_failure"],
                )
            ],
            health_endpoint="browser_extension_snapshot",
            task_types=["browser_session.click_text"],
            status="available",
        )

        issues = manifest.validate()

        self.assertIn("capability_prefix_mismatch:gui.click_point", issues)
        self.assertIn("capability:gui.click_point:invalid_risk_class:unknown_risk", issues)
        self.assertIn("capability:gui.click_point:invalid_timeout", issues)
        self.assertIn("capability:gui.click_point:missing_input_schema", issues)
        self.assertIn("capability:gui.click_point:missing_output_schema", issues)
        self.assertIn("capability:gui.click_point:invalid_failure_category:mystery_failure", issues)


if __name__ == "__main__":
    unittest.main()
