from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.execution.selection_policy import (
    choose_execution_lane,
    choose_fallback_lane,
)


class BrowserExecutionSelectionTests(unittest.TestCase):
    def test_prefers_playwright_when_structured_and_installed(self) -> None:
        lane = choose_execution_lane(structured_path_available=True, playwright_installed=True)
        self.assertEqual(lane, "playwright")

    def test_falls_back_to_cdp_when_no_playwright(self) -> None:
        lane = choose_execution_lane(structured_path_available=True, playwright_installed=False)
        self.assertEqual(lane, "cdp")

    def test_fallback_lane_advances(self) -> None:
        self.assertEqual(choose_fallback_lane("playwright"), "cdp")


if __name__ == "__main__":
    unittest.main()
