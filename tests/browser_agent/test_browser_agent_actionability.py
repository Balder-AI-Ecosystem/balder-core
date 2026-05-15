from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.schemas.action_schema import BrowserAction
from ecosystem.domains.desktop_control.browser_agent.safety.action_guard import guard_action
from ecosystem.domains.desktop_control.browser_agent.safety.actionability import assess_actionability


class BrowserAgentActionabilityTests(unittest.TestCase):
    def test_assess_actionability_ok(self) -> None:
        r = assess_actionability(visible=True, enabled=True)
        self.assertTrue(r.ok)

    def test_guard_blocks_obscured(self) -> None:
        r = assess_actionability(visible=True, enabled=True, obscured=True)
        action = BrowserAction(intent="click", risk_level="low")
        ok, reason = guard_action(action, r)
        self.assertFalse(ok)
        self.assertEqual(reason, "not_actionable")


if __name__ == "__main__":
    unittest.main()
