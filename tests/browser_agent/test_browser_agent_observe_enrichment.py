from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.observe_enrichment import page_state_from_observe_evidence


class BrowserAgentObserveEnrichmentTests(unittest.TestCase):
    def test_page_state_from_extension_evidence(self) -> None:
        ev = {
            "observed_url": "https://example.com/login",
            "window_title": "Sign in",
            "visible_text": "Welcome back",
            "summary": "Login page",
            "model": "browser_extension",
            "via": "browser_extension",
            "elements": [
                {"tag": "a", "label": "Latest movies", "type": "link", "name": "latest"},
                {"tag": "button", "label": "Search", "type": "button", "name": "search"},
            ],
            "forms": {
                "controls": [
                    {"tag": "button", "label": "Go", "type": "submit", "name": ""},
                ]
            },
            "key_points": ["Trending anime", "Top reviews", "Latest movies"],
        }
        ps = page_state_from_observe_evidence(ev)
        self.assertIsNotNone(ps)
        assert ps is not None
        self.assertEqual(ps.get("url"), "https://example.com/login")
        self.assertEqual(ps.get("page_type"), "login")
        self.assertEqual(ps.get("source"), "extension")
        self.assertTrue(len(ps.get("primary_actions") or []) >= 1)
        self.assertTrue(len(ps.get("links") or []) >= 1)
        self.assertTrue(len(ps.get("sections") or []) >= 1)
        self.assertTrue(len(ps.get("toolbars") or []) >= 1)
        self.assertIn("Trending anime", [str(item.get("label") or "") for item in (ps.get("content_items") or [])])


if __name__ == "__main__":
    unittest.main()
