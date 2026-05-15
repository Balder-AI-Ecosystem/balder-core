from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.schemas.action_schema import BrowserAction
from ecosystem.domains.desktop_control.browser_agent.safety.confirmation_gate import requires_confirmation


class BrowserAgentConfirmationGateTests(unittest.TestCase):
    def test_download_requires_confirmation(self) -> None:
        req = requires_confirmation(BrowserAction(intent="download", risk_level="low"))
        self.assertTrue(req.required)

    def test_low_risk_observe_does_not_require_confirmation(self) -> None:
        req = requires_confirmation(BrowserAction(intent="observe", risk_level="low"))
        self.assertFalse(req.required)


if __name__ == "__main__":
    unittest.main()
