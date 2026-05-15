from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.schemas import (
    BrowserAction,
    BrowserFailureReport,
    BrowserPageState,
)


class DesktopControlSchemaTests(unittest.TestCase):
    def test_page_state_roundtrip(self) -> None:
        raw = {
            "url": "https://example.com/login",
            "title": "Sign in",
            "page_type": "login",
            "links": [{"label": "Latest movies", "kind": "anchor"}],
            "content_items": [{"label": "Trending anime", "kind": "content"}],
            "toolbars": [{"label": "Primary toolbar", "items": [{"label": "Search", "kind": "button"}]}],
            "source": "extension",
            "confidence": 0.9,
            "navigation_state": {"loading": False, "popup_open": False},
        }
        model = BrowserPageState.model_validate(raw)
        dumped = model.model_dump()
        self.assertEqual(dumped["url"], "https://example.com/login")
        self.assertEqual(dumped["page_type"], "login")
        self.assertEqual(dumped["links"][0]["label"], "Latest movies")

    def test_action_schema_defaults(self) -> None:
        a = BrowserAction(action_id="a1", intent="click")
        self.assertEqual(a.intent, "click")
        self.assertEqual(a.strategy, "locator_primary")

    def test_failure_schema(self) -> None:
        f = BrowserFailureReport(failure_category="timeout", stage="execute", detail="slow")
        self.assertTrue(f.safe_to_retry)
        dumped = f.model_dump()
        self.assertEqual(dumped["failure_category"], "timeout")
        self.assertEqual(dumped["stage"], "execute")


if __name__ == "__main__":
    unittest.main()
