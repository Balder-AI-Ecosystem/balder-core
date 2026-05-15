from __future__ import annotations

import unittest

from ecosystem.evaluation_layer.readiness.desktop_control_flow import DesktopControlFlowRunner


class BrowserAgentRegressionSuiteTests(unittest.TestCase):
    def test_packaged_modules_import_cleanly(self) -> None:
        """Lightweight smoke import pack — full desktop flow remains in test_desktop_control_flow."""

        import ecosystem.domains.desktop_control.browser_agent.execution.cdp_adapter as cdp  # noqa: F401
        import ecosystem.domains.desktop_control.browser_agent.execution.download_manager as dl  # noqa: F401
        import ecosystem.domains.desktop_control.browser_agent.execution.extension_sensor_bridge as es  # noqa: F401
        import ecosystem.domains.desktop_control.browser_agent.memory.action_history as ah  # noqa: F401
        import ecosystem.domains.desktop_control.browser_agent.planning.planner as pl  # noqa: F401
        import ecosystem.domains.desktop_control.browser_agent.safety.risk_classifier as rc  # noqa: F401

        self.assertTrue(True)

    def test_desktop_control_flow_runner_exposes_basic_browser_agent_cases(self) -> None:
        runner = DesktopControlFlowRunner()
        self.assertTrue(hasattr(runner, "_case_click_text_verify_recovery"))
        self.assertTrue(hasattr(runner, "_case_fill_field_verify_recovery"))


if __name__ == "__main__":
    unittest.main()
