from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.debug.flow_formatter import format_flow_text
from ecosystem.domains.desktop_control.browser_agent.debug.replay_tools import browser_agent_dashboard_attachment
from ecosystem.domains.desktop_control.browser_agent.debug.timeline_adapter import map_tool_timeline_to_trace_events
from ecosystem.domains.desktop_control.browser_agent.debug.trace_logger import default_browser_trace_logger


class BrowserAgentTraceLoggerTests(unittest.TestCase):
    def setUp(self) -> None:
        default_browser_trace_logger().reset()

    def tearDown(self) -> None:
        default_browser_trace_logger().reset()

    def test_trace_logger_records_ordered_events(self) -> None:
        log = default_browser_trace_logger()
        log.append(stage="OBSERVE", name="page", detail="url")
        log.append(stage="EXECUTE", name="CLICK", detail="submit")
        data = log.to_serializable()
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]["stage"], "OBSERVE")
        self.assertEqual(data[1]["seq"], 2)

    def test_format_flow_text(self) -> None:
        log = default_browser_trace_logger()
        log.append(stage="VERIFY", name="ok", detail="done")
        text = format_flow_text(log.events())
        self.assertIn("VERIFY", text)
        self.assertIn("ok", text)

    def test_timeline_adapter_maps_observe(self) -> None:
        events = map_tool_timeline_to_trace_events(
            [{"action": "observe_page", "detail": "x", "status": "completed"}]
        )
        self.assertEqual(events[0].stage, "OBSERVE")

    def test_dashboard_attachment_uses_live_trace_when_present(self) -> None:
        log = default_browser_trace_logger()
        log.append(stage="EXECUTE", name="fill", detail="email")
        att = browser_agent_dashboard_attachment(include_sample_when_empty=True)
        self.assertGreaterEqual(len(att["replay_lines"]), 1)
        self.assertTrue(any("fill" in line for line in att["replay_lines"]))

    def test_dashboard_attachment_prefers_latest_execution_timeline(self) -> None:
        latest_execution = {
            "output": {
                "evidence": {
                    "timeline": [
                        {
                            "step": 1,
                            "action": "observe_page",
                            "label": "Signup page",
                            "detail": "snapshot",
                            "status": "completed",
                            "evidence": {"summary": "page visible"},
                        },
                        {
                            "step": 2,
                            "action": "fill_field",
                            "label": "Email",
                            "detail": "typed value",
                            "status": "completed",
                            "evidence": {"value": "demo@example.com"},
                        },
                    ]
                }
            }
        }
        att = browser_agent_dashboard_attachment(
            latest_execution=latest_execution,
            include_sample_when_empty=True,
        )
        self.assertEqual(att["source"], "tool_action_manager.timeline")
        self.assertEqual(len(att["events"]), 2)
        self.assertTrue(any("OBSERVE" in line for line in att["replay_lines"]))
        self.assertTrue(any("fill_field" in line for line in att["replay_lines"]))


if __name__ == "__main__":
    unittest.main()
