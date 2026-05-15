from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.schemas.page_state_schema import BrowserPageState
from ecosystem.domains.desktop_control.browser_agent.sensors.network_observer import (
    NetworkObserverState,
    merge_navigation_into_page_state,
)


class BrowserAgentNetworkObserverTests(unittest.TestCase):
    def test_merge_navigation_updates_flags(self) -> None:
        net = NetworkObserverState()
        net.apply_event({"type": "url_change", "url": "https://a.test/1"})
        net.apply_event({"type": "url_change", "url": "https://a.test/2"})
        net.apply_event({"type": "loading", "value": True})
        net.apply_event({"type": "download_start"})
        page = BrowserPageState(url="https://a.test/0", title="t")
        merged = merge_navigation_into_page_state(page, net)
        self.assertEqual(merged.url, "https://a.test/2")
        self.assertTrue(merged.navigation_state.download_pending)
        self.assertTrue(merged.navigation_state.loading)


if __name__ == "__main__":
    unittest.main()
