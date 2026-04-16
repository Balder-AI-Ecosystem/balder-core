import unittest
from pathlib import Path
from uuid import uuid4

import shutil

from ecosystem.graph.runtime_graph import GraphResolver, GraphRuntimeMonitor


class ExecutionTracingTests(unittest.TestCase):
    def test_graph_resolver_builds_context_from_flow_and_graph_files(self) -> None:
        context = GraphResolver().build_context(flow_id="chat")

        self.assertIn("[GRAPH_FLOW]", context)
        self.assertIn("flow_id=chat", context)
        self.assertIn("[GRAPH_SOURCE]", context)

    def test_runtime_monitor_records_nodes_and_root_cause(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"trace_test_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        logs_dir = temp_root / "logs"
        graph_root = temp_root / "graph_system"
        try:
            monitor = GraphRuntimeMonitor(state_dir=state_dir, logs_dir=logs_dir, graph_root=graph_root)
            trace_id = "trace-123"

            monitor.start_trace(
                trace_id=trace_id,
                flow_id="chat",
                trace_kind="request",
                metadata={"mode": "chat"},
            )
            monitor.record_event(
                {
                    "ts": "2026-04-05T00:00:00+00:00",
                    "kind": "progress",
                    "trace_id": trace_id,
                    "flow_id": "chat",
                    "payload": {"step": "ANALYSIS", "message": "Intent routing"},
                }
            )
            monitor.record_event(
                {
                    "ts": "2026-04-05T00:00:01+00:00",
                    "kind": "error",
                    "trace_id": trace_id,
                    "flow_id": "chat",
                    "payload": {"step": "REASONING", "message": "Timeout expired"},
                }
            )
            monitor.complete_trace(trace_id=trace_id, status="warning", message="Timeout expired")
            monitor.start_trace(
                trace_id="trace-124",
                flow_id="chat",
                trace_kind="request",
                metadata={"mode": "chat"},
            )
            monitor.record_event(
                {
                    "ts": "2026-04-05T00:00:02+00:00",
                    "kind": "progress",
                    "trace_id": "trace-124",
                    "flow_id": "chat",
                    "payload": {"step": "ANALYSIS", "message": "Intent routing"},
                }
            )
            monitor.record_event(
                {
                    "ts": "2026-04-05T00:00:03+00:00",
                    "kind": "turn_completed",
                    "trace_id": "trace-124",
                    "flow_id": "chat",
                    "payload": {"step": "DONE", "message": "Recovered"},
                }
            )

            snapshot = monitor.snapshot()
            trace = snapshot["recent_traces"][0]
            replay = monitor.replay_last_failed_trace()
            compare = monitor.compare_traces(after_trace_id="trace-124")

            self.assertEqual(trace["trace_id"], trace_id)
            self.assertEqual(trace["status"], "warning")
            self.assertEqual(trace["root_cause"]["node_id"], "reasoning")
            self.assertEqual(trace["root_cause"]["error_type"], "timeout")
            self.assertEqual(trace["root_cause"]["suspected_dependency"], "reasoning_model")
            self.assertIn("analysis", trace["root_cause"]["upstream_nodes"])
            self.assertTrue((logs_dir / "execution_traces.jsonl").exists())
            self.assertTrue((state_dir / "graph_incidents.json").exists())
            self.assertTrue((state_dir / "latest_trace_replay.json").exists())
            self.assertTrue((state_dir / "latest_trace_compare.json").exists())
            self.assertTrue((graph_root / "decision_graph" / "runtime_incidents.md").exists())
            self.assertEqual(replay["status"], "ready")
            self.assertEqual(replay["trace_id"], trace_id)
            self.assertIn("ANALYSIS", replay["step_path"])
            self.assertIn("reasoning", replay["node_path"])
            self.assertEqual(compare["status"], "ready")
            self.assertEqual(compare["before_trace_id"], trace_id)
            self.assertEqual(compare["after_trace_id"], "trace-124")
            self.assertTrue(compare["resolved"])
            self.assertIn("reasoning", compare["recovered_nodes"])
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
