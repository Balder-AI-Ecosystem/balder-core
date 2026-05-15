from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.debug.flow_formatter import format_flow_for_viewer
from ecosystem.domains.desktop_control.browser_agent.resolvers.candidate_ranker import RankedCandidate
from ecosystem.domains.desktop_control.browser_agent.resolvers.element_resolver import resolve_element
from ecosystem.domains.desktop_control.browser_agent.resolvers.locator_builder import LocatorCandidate
from ecosystem.domains.desktop_control.browser_agent.sensors.visual_reader import visual_read_stub


class BrowserAgentReadinessTests(unittest.TestCase):
    def test_ambiguous_resolution_does_not_pick_when_tied(self) -> None:
        ranked = [
            RankedCandidate(LocatorCandidate("text", "A"), 3.0),
            RankedCandidate(LocatorCandidate("text", "B"), 3.0),
        ]
        result = resolve_element(ranked, score_epsilon=0.25)
        self.assertTrue(result.ambiguous)
        self.assertIsNone(result.chosen)

    def test_vision_stub_stays_low_confidence(self) -> None:
        v = visual_read_stub()
        self.assertLessEqual(v.confidence, 0.01)

    def test_replay_lines_are_human_readable_for_basic_verify_recover_flow(self) -> None:
        lines = format_flow_for_viewer(
            [
                {"seq": 1, "stage": "EXECUTE", "name": "click_text", "detail": "Create new account"},
                {"seq": 2, "stage": "VERIFY", "name": "post_action", "detail": "missing"},
                {"seq": 3, "stage": "RECOVER", "name": "requery_snapshot", "detail": "completed"},
                {"seq": 4, "stage": "VERIFY", "name": "post_action", "detail": "ok"},
            ]
        )
        self.assertEqual(len(lines), 4)
        self.assertIn("RECOVER", lines[2])


if __name__ == "__main__":
    unittest.main()
