from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.structured_gate import (
    analyze_structured_locator_ranking,
    should_run_structured_locator_gate,
)


class BrowserAgentStructuredGateTests(unittest.TestCase):
    def test_should_skip_without_structured_hints(self) -> None:
        self.assertFalse(should_run_structured_locator_gate({"nearby_text": "x"}))
        self.assertTrue(
            should_run_structured_locator_gate(
                {"target_role": "button", "name": "OK", "testid": "t"}
            )
        )

    def test_ambiguous_ranking(self) -> None:
        out = analyze_structured_locator_ranking(
            label="Go",
            semantic_target={"target_role": "button", "name": "Submit", "testid": "a", "id": "b"},
        )
        self.assertEqual(out["status"], "ambiguous")
        self.assertTrue(len(out.get("alternatives") or []) >= 2)

    def test_ok_ranking_exposes_selector(self) -> None:
        out = analyze_structured_locator_ranking(
            label="Email",
            semantic_target={"id": "email-input", "target_role": "textbox"},
        )
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["selector"], "#email-input")
        self.assertEqual(out["kind"], "accessible")


if __name__ == "__main__":
    unittest.main()
