from __future__ import annotations

import unittest

from pydantic import ValidationError

from ecosystem.domains.desktop_control.browser_agent.memory.agent_history import BrowserAgentHistory
from ecosystem.domains.desktop_control.browser_agent.memory.session_store import BrowserSessionStore
from ecosystem.domains.desktop_control.browser_agent.schemas.page_state_schema import BrowserPageState
from ecosystem.domains.desktop_control.browser_agent.schemas.result_schema import BrowserActionResult
from ecosystem.domains.desktop_control.browser_agent.schemas.session_schema import (
    BrowserAgentSettings,
    BrowserDomainPolicy,
    BrowserToolDescriptor,
)


class BrowserAgentSessionContractTests(unittest.TestCase):
    def test_domain_policy_allows_exact_and_subdomain(self) -> None:
        policy = BrowserDomainPolicy(allowed_domains=["example.com"])
        self.assertTrue(policy.is_allowed("https://example.com/path"))
        self.assertTrue(policy.is_allowed("https://app.example.com/path"))
        self.assertFalse(policy.is_allowed("https://example.org/path"))

    def test_domain_policy_blocks_prohibited_domain_first(self) -> None:
        policy = BrowserDomainPolicy(
            allowed_domains=["example.com"],
            prohibited_domains=["billing.example.com"],
        )
        self.assertFalse(policy.is_allowed("https://billing.example.com/pay"))
        self.assertTrue(policy.is_allowed("https://docs.example.com/read"))

    def test_domain_policy_rejects_wildcard_tld(self) -> None:
        with self.assertRaises(ValidationError):
            BrowserDomainPolicy(allowed_domains=["*.com"])
        with self.assertRaises(ValidationError):
            BrowserDomainPolicy(prohibited_domains=["*"])

    def test_agent_settings_vision_auto_uses_confidence_threshold(self) -> None:
        settings = BrowserAgentSettings(use_vision="auto")
        self.assertTrue(settings.should_send_screenshot(structured_state_confidence=0.2))
        self.assertFalse(settings.should_send_screenshot(structured_state_confidence=0.9))

    def test_tool_descriptor_validates_name(self) -> None:
        tool = BrowserToolDescriptor(name="browser.click", description="Click a target")
        self.assertEqual(tool.name, "browser.click")
        with self.assertRaises(ValidationError):
            BrowserToolDescriptor(name="browser click")

    def test_action_result_round_trips_to_tool_result(self) -> None:
        result = BrowserActionResult.completed("ok", extracted_content="content")
        dumped = result.to_tool_result()
        self.assertEqual(dumped["status"], "completed")
        self.assertEqual(dumped["extracted_content"], "content")

    def test_session_store_records_browser_history(self) -> None:
        store = BrowserSessionStore()
        store.update_page(BrowserPageState(url="https://example.com", title="Example"))
        step = store.record_action_result(
            action_name="extract",
            action={"query": "headline"},
            result=BrowserActionResult.completed("extracted", extracted_content="Hello"),
        )
        self.assertEqual(step.url, "https://example.com")
        self.assertEqual(store.history.visited_urls(), ["https://example.com"])
        self.assertEqual(store.history.action_names(), ["extract"])
        self.assertEqual(store.history.extracted_contents(), ["Hello"])

    def test_browser_history_keeps_recent_items(self) -> None:
        history = BrowserAgentHistory()
        for index in range(3):
            history.add_step(
                store_step(index),
                max_items=2,
            )
        self.assertEqual(history.action_names(), ["action-1", "action-2"])


def store_step(index: int):
    from ecosystem.domains.desktop_control.browser_agent.memory.agent_history import BrowserHistoryStep

    return BrowserHistoryStep(
        url=f"https://example.com/{index}",
        action_name=f"action-{index}",
        result=BrowserActionResult.completed("ok", duration_ms=10),
        duration_ms=10,
    )


if __name__ == "__main__":
    unittest.main()
