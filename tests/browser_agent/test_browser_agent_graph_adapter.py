from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.memory.graph_adapter import project_trace_to_edges


class BrowserAgentGraphAdapterTests(unittest.TestCase):
    def test_project_trace_builds_chain(self) -> None:
        events = [
            {"seq": 1, "stage": "OBSERVE", "name": "page"},
            {"seq": 2, "stage": "EXECUTE", "name": "CLICK"},
        ]
        edges = project_trace_to_edges(events)
        self.assertGreaterEqual(len(edges), 1)
        self.assertEqual(edges[0].relation, "next")


if __name__ == "__main__":
    unittest.main()
