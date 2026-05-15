from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.planning.recovery_ladder import (
    next_recovery_level,
    plan_recovery,
)


class BrowserAgentRecoveryLadderTests(unittest.TestCase):
    def test_next_level_caps_at_four(self) -> None:
        self.assertEqual(next_recovery_level(None), 1)
        self.assertEqual(next_recovery_level(4), 4)

    def test_plan_recovery_includes_mode_switch(self) -> None:
        p = plan_recovery(3, failure_detail="stuck")
        self.assertEqual(p["level"], 3)
        self.assertEqual(p["action"], "mode_switch")


if __name__ == "__main__":
    unittest.main()
