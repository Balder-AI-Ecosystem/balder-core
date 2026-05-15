from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.sensors.accessibility_reader import read_accessibility_snapshot


class BrowserAgentAccessibilityReaderTests(unittest.TestCase):
    def test_read_list_payload(self) -> None:
        snap = read_accessibility_snapshot([{"role": "button", "name": "OK"}])
        self.assertEqual(len(snap.nodes), 1)

    def test_read_wrapped_nodes(self) -> None:
        snap = read_accessibility_snapshot({"nodes": [{"role": "link", "name": "Home"}]})
        self.assertEqual(snap.source, "cdp")


if __name__ == "__main__":
    unittest.main()
