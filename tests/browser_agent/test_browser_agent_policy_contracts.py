from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.planning.policy_engine import PolicyContext, allow_execution
from ecosystem.domains.desktop_control.browser_agent.schemas.action_schema import BrowserAction
from ecosystem.domains.desktop_control.browser_agent.safety.risk_classifier import classify_browser_risk


class BrowserAgentPolicyContractTests(unittest.TestCase):
    def test_high_risk_requires_confirmation_in_policy_engine(self) -> None:
        action = BrowserAction(intent="click", risk_level="high")
        ctx = PolicyContext(capability_id="browser.click", risk_class="external_write", user_confirmed=False)
        self.assertFalse(allow_execution(action, ctx))

    def test_risk_classifier_external_write_for_high_risk_click(self) -> None:
        action = BrowserAction(intent="click", risk_level="high")
        self.assertEqual(classify_browser_risk(action), "external_write")


if __name__ == "__main__":
    unittest.main()
