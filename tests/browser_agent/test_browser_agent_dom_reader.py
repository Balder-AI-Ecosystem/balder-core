from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.sensors.dom_reader import read_dom_outline


class BrowserAgentDomReaderTests(unittest.TestCase):
    def test_read_dom_outline_counts_tags(self) -> None:
        payload = {
            "nodes": [
                {"tag": "button", "text": "Go", "clickable": True},
                {"tag": "input", "clickable": False},
            ]
        }
        outline = read_dom_outline(payload)
        self.assertEqual(outline.raw_node_count, 2)
        self.assertGreaterEqual(outline.tag_counts.get("button", 0), 1)
        self.assertIn("Go", outline.interactive_hints)


if __name__ == "__main__":
    unittest.main()
