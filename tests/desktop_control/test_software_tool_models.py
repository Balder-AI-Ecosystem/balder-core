"""Desktop tool models ↔ kernel contract (G5 + liên G1)."""

import unittest

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest, ToolActionResult


class SoftwareToolModelsContractTests(unittest.TestCase):
    def test_tool_action_request_to_task_request_validates(self) -> None:
        req = ToolActionRequest(adapter_name="web_browser", action="open_url", target="https://example.com")
        tr = req.to_task_request(task_id="tid-desktop-1")
        self.assertEqual(tr.task_id, "tid-desktop-1")
        self.assertEqual(tr.validate(), [])

    def test_tool_action_result_to_task_result_validates(self) -> None:
        res = ToolActionResult(
            request_id="tid-desktop-2",
            updated_at="2026-04-18T00:00:00Z",
            adapter_name="web_browser",
            action="open_url",
            target="https://example.com",
            status="completed",
            detail="ok",
            dry_run=False,
            confirmed=True,
            policy_approved=True,
            requires_confirmation=False,
        )
        kr = res.to_task_result()
        self.assertEqual(kr.task_id, "tid-desktop-2")
        self.assertEqual(kr.validate(), [])


if __name__ == "__main__":
    unittest.main()
