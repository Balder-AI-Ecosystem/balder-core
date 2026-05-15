"""Phase 0: stable imports for browser_agent via desktop_control facade."""

from __future__ import annotations

import unittest


class DesktopControlBrowserAgentBoundaryTests(unittest.TestCase):
    def test_desktop_control_reexports_browser_agent_symbols(self) -> None:
        from ecosystem.domains import desktop_control as dc

        self.assertTrue(hasattr(dc, "BrowserPageState"))
        self.assertTrue(hasattr(dc, "BrowserAction"))
        self.assertTrue(hasattr(dc, "BrowserFailureReport"))
        self.assertTrue(hasattr(dc, "BrowserTraceLogger"))
        self.assertTrue(hasattr(dc, "map_tool_timeline_to_trace_events"))
        self.assertTrue(hasattr(dc, "browser_agent_dashboard_attachment"))

    def test_browser_agent_subpackage_imports(self) -> None:
        from ecosystem.domains.desktop_control.browser_agent import sensors
        from ecosystem.domains.desktop_control.browser_agent.execution import PlaywrightExecutionAdapter
        from ecosystem.domains.desktop_control.browser_agent.memory import BrowserSessionStore
        from ecosystem.domains.desktop_control.browser_agent.planning import plan_recovery
        from ecosystem.domains.desktop_control.browser_agent.resolvers import build_locator_candidates
        from ecosystem.domains.desktop_control.browser_agent.safety import assess_actionability

        self.assertTrue(callable(build_locator_candidates))
        self.assertTrue(callable(plan_recovery))
        self.assertIsNotNone(PlaywrightExecutionAdapter)
        self.assertIsNotNone(BrowserSessionStore)
        self.assertTrue(callable(assess_actionability))
        self.assertTrue(hasattr(sensors, "classify_page"))


if __name__ == "__main__":
    unittest.main()
