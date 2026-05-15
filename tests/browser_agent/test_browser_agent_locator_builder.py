from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.resolvers.locator_builder import build_locator_candidates


class BrowserAgentLocatorBuilderTests(unittest.TestCase):
    def test_priority_chain_includes_accessible_and_testid(self) -> None:
        cands = build_locator_candidates(role="button", name="Go", testid="submit-btn")
        kinds = [c.kind for c in cands]
        self.assertIn("accessible", kinds)
        self.assertIn("testid", kinds)


if __name__ == "__main__":
    unittest.main()
