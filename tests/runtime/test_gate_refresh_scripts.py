import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts import run_promotion_gate, run_transcript_gate


class _Decision:
    def __init__(self, verdict: str) -> None:
        self.decision_id = "decision-test"
        self.candidate_id = "none"
        self.verdict = verdict
        self.canary_required = False


def test_run_transcript_gate_returns_success_for_green_gate() -> None:
    runner = SimpleNamespace(run=lambda max_traces: {"overall_status": "pass", "max_traces": max_traces})

    with patch.object(run_transcript_gate, "TranscriptGradeRunner", return_value=runner):
        assert run_transcript_gate.main(["--max-traces", "3"]) == 0


def test_run_transcript_gate_returns_failure_for_degraded_gate() -> None:
    runner = SimpleNamespace(run=lambda max_traces: {"overall_status": "degraded", "max_traces": max_traces})

    with patch.object(run_transcript_gate, "TranscriptGradeRunner", return_value=runner):
        assert run_transcript_gate.main([]) == 1


def test_run_promotion_gate_returns_success_when_ready() -> None:
    decision = _Decision("ready")
    gate = SimpleNamespace(
        decide=lambda **kwargs: (decision, "runtime/state/latest_promotion_decision.json"),
        snapshot_canary=lambda: {"status": "idle"},
    )

    with patch.object(run_promotion_gate, "PromotionGate", return_value=gate):
        assert run_promotion_gate.main(["--run-id", "test"]) == 0


def test_run_promotion_gate_returns_failure_when_deferred() -> None:
    decision = _Decision("defer")
    gate = SimpleNamespace(
        decide=lambda **kwargs: (decision, "runtime/state/latest_promotion_decision.json"),
        snapshot_canary=lambda: {"status": "idle"},
    )

    with patch.object(run_promotion_gate, "PromotionGate", return_value=gate):
        assert run_promotion_gate.main(["--run-id", "test", "--disable-promotion"]) == 1


def test_run_transcript_gate_refreshes_from_runtime_root() -> None:
    runtime_root = _runtime_root("transcript")
    state_dir = runtime_root / "state"
    outputs_dir = runtime_root / "outputs"
    state_dir.mkdir(parents=True)
    outputs_dir.mkdir(parents=True)
    report = outputs_dir / "transcript_grade_test.md"
    report.write_text("# transcript\n", encoding="utf-8")
    (state_dir / "latest_transcript_grade.json").write_text(
        json.dumps(
            {
                "overall_status": "pass",
                "total_transcripts": 2,
                "passed_transcripts": 2,
                "report_path": str(report),
            }
        ),
        encoding="utf-8",
    )

    assert run_transcript_gate.main(["--runtime-root", str(runtime_root), "--max-traces", "5"]) == 0
    payload = json.loads((state_dir / "latest_transcript_gate_check.json").read_text(encoding="utf-8"))
    assert payload["overall_status"] == "pass"
    assert payload["total_transcripts"] == 2
    assert payload["max_traces"] == 5


def test_run_promotion_gate_refreshes_from_runtime_root() -> None:
    runtime_root = _runtime_root("promotion")
    state_dir = runtime_root / "state"
    outputs_dir = runtime_root / "outputs"
    state_dir.mkdir(parents=True)
    outputs_dir.mkdir(parents=True)
    (outputs_dir / "promotion_decision_test.md").write_text("# promotion\n", encoding="utf-8")
    (state_dir / "latest_promotion_decision.json").write_text(
        json.dumps(
            {
                "decision_id": "decision-test",
                "candidate_id": "none",
                "verdict": "ready",
                "reason": "green",
                "canary_required": False,
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "latest_canary_state.json").write_text(
        json.dumps({"status": "idle", "notes": "No active canary."}),
        encoding="utf-8",
    )

    assert run_promotion_gate.main(["--runtime-root", str(runtime_root)]) == 0
    payload = json.loads((state_dir / "latest_promotion_gate_check.json").read_text(encoding="utf-8"))
    assert payload["verdict"] == "ready"
    assert payload["canary_status"] == "idle"
    assert payload["decision_id"] == "decision-test"


def _runtime_root(label: str) -> Path:
    root = Path("runtime") / "tmp" / "gate_refresh_scripts" / f"{label}-{uuid.uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    return root
