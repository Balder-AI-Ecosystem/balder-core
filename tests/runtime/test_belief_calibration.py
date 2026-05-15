from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ecosystem.runtime.belief_calibration import record_belief_calibration_event


class BeliefCalibrationTests(unittest.TestCase):
    def test_record_belief_calibration_event_writes_event_and_summary(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            state_dir = Path(temp_dir)
            result = record_belief_calibration_event(
                belief_summary={
                    "task_type": "web_research",
                    "observations": [{"source": "web_search"}, {"source": "grounding_contract"}],
                },
                belief_policy_summary={
                    "belief_action": "fetch_more",
                    "runtime_action_family": "fetch_more",
                    "aligned": True,
                },
                belief_policy_analytics={"mismatch_kind": None},
                session_id="calibration-test",
                action="search_web_fresh_news",
                control_mode="fetch_more",
                state_dir=state_dir,
            )

            event_path = Path(result["event_path"])
            summary_path = Path(result["summary_path"])
            self.assertTrue(event_path.exists())
            self.assertTrue(summary_path.exists())
            lines = event_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            event = json.loads(lines[0])
            self.assertEqual(event["task_type"], "web_research")
            self.assertTrue(event["aligned"])
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(summary["total_events"], 1)
            self.assertEqual(summary["aligned_events"], 1)
            self.assertEqual(summary["by_source"]["web_search"]["events"], 1)
            self.assertEqual(summary["by_source"]["grounding_contract"]["aligned"], 1)