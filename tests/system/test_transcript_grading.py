import json
import shutil
import unittest
from pathlib import Path
from uuid import uuid4

from ecosystem.evaluation_layer.benchmarks import TranscriptGradeRunner


class TranscriptGradeTests(unittest.TestCase):
    def test_transcript_grader_scores_recent_chat_traces(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"transcript_grade_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "recent_traces": [
                    {
                        "trace_id": "trace-ok",
                        "trace_kind": "chat_turn",
                        "flow_id": "chat",
                        "status": "completed",
                        "started_at": "2026-04-05T00:00:00+00:00",
                        "ended_at": "2026-04-05T00:00:05+00:00",
                        "last_message": "Xin chao.",
                        "root_cause": None,
                        "timeline": [{"step": "ANALYSIS"}, {"step": "REASONING"}],
                        "nodes": [{"node_id": "response", "last_message": "Xin chao."}],
                    },
                    {
                        "trace_id": "trace-fail",
                        "trace_kind": "chat_turn",
                        "flow_id": "chat",
                        "status": "completed",
                        "started_at": "2026-04-05T00:00:10+00:00",
                        "ended_at": "2026-04-05T00:00:18+00:00",
                        "last_message": "fallback",
                        "root_cause": {
                            "error_type": "runtime_error",
                            "error_message": "model down",
                        },
                        "timeline": [{"step": "ANALYSIS"}, {"step": "REASONING"}],
                        "nodes": [{"node_id": "response", "last_message": "fallback"}],
                    },
                ]
            }
            (state_dir / "live_execution_graph.json").write_text(json.dumps(payload), encoding="utf-8")
            (state_dir / "latest_trace_compare.json").write_text(
                json.dumps(
                    {
                        "status": "ready",
                        "before_trace_id": "trace-fail",
                        "after_trace_id": "trace-ok",
                        "resolved": True,
                    }
                ),
                encoding="utf-8",
            )

            result = TranscriptGradeRunner(state_dir=state_dir, outputs_dir=outputs_dir).run()

            self.assertEqual(result["overall_status"], "degraded")
            self.assertEqual(result["total_transcripts"], 2)
            self.assertEqual(result["passed_transcripts"], 1)
            self.assertTrue((state_dir / "latest_transcript_grade.json").exists())
            self.assertTrue(Path(result["report_path"]).exists())
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_transcript_grader_fails_missing_required_step_coverage(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"transcript_grade_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "recent_traces": [
                    {
                        "trace_id": "trace-missing-reasoning",
                        "trace_kind": "chat_turn",
                        "flow_id": "chat",
                        "status": "completed",
                        "started_at": "2026-04-05T00:00:00+00:00",
                        "ended_at": "2026-04-05T00:00:05+00:00",
                        "last_message": "Xin chao.",
                        "root_cause": None,
                        "timeline": [{"step": "ANALYSIS"}],
                        "nodes": [{"node_id": "response", "last_message": "Xin chao."}],
                    }
                ]
            }
            (state_dir / "live_execution_graph.json").write_text(json.dumps(payload), encoding="utf-8")
            (state_dir / "latest_trace_compare.json").write_text(json.dumps({"status": "empty"}), encoding="utf-8")

            result = TranscriptGradeRunner(state_dir=state_dir, outputs_dir=outputs_dir).run()

            self.assertEqual(result["overall_status"], "degraded")
            self.assertEqual(result["passed_transcripts"], 0)
            self.assertEqual(result["items"][0]["verdict"], "fail")
            self.assertEqual(result["items"][0]["note"], "missing:step_coverage_ok")
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)

    def test_transcript_grader_skips_incomplete_running_traces(self) -> None:
        temp_root = Path("runtime") / "tmp" / f"transcript_grade_{uuid4().hex[:8]}"
        state_dir = temp_root / "state"
        outputs_dir = temp_root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            payload = {
                "recent_traces": [
                    {
                        "trace_id": "trace-running",
                        "trace_kind": "chat_turn",
                        "flow_id": "chat",
                        "status": "running",
                        "updated_at": "2026-04-05T00:00:10+00:00",
                        "last_message": "Trace initialized.",
                        "timeline": [],
                        "nodes": [],
                    },
                    {
                        "trace_id": "trace-ok",
                        "trace_kind": "chat_turn",
                        "flow_id": "chat",
                        "status": "completed",
                        "updated_at": "2026-04-05T00:00:00+00:00",
                        "started_at": "2026-04-05T00:00:00+00:00",
                        "ended_at": "2026-04-05T00:00:03+00:00",
                        "last_message": "Xin chao.",
                        "root_cause": None,
                        "timeline": [{"step": "ANALYSIS"}, {"step": "REASONING"}],
                        "nodes": [{"node_id": "response", "last_message": "Xin chao."}],
                    },
                ]
            }
            (state_dir / "live_execution_graph.json").write_text(json.dumps(payload), encoding="utf-8")
            (state_dir / "latest_trace_compare.json").write_text(json.dumps({"status": "empty"}), encoding="utf-8")

            result = TranscriptGradeRunner(state_dir=state_dir, outputs_dir=outputs_dir).run()

            self.assertEqual(result["overall_status"], "pass")
            self.assertEqual(result["total_transcripts"], 1)
            self.assertEqual(result["passed_transcripts"], 1)
            self.assertEqual(result["items"][0]["trace_id"], "trace-ok")
        finally:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
