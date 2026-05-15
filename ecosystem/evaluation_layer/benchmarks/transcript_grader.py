from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class TranscriptGradeItem:
    trace_id: str
    flow_id: str
    status: str
    duration_seconds: float
    response_present: bool
    failure_free: bool
    step_coverage_ok: bool
    latency_ok: bool
    compare_resolved: bool
    score: float
    verdict: str
    note: str


@dataclass
class TranscriptGradeResult:
    updated_at: str
    overall_status: str
    total_transcripts: int
    passed_transcripts: int
    pass_rate: float
    items: list[TranscriptGradeItem]
    report_path: str


class TranscriptGradeRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_transcript_grade.json"

    def run(self, *, max_traces: int = 8) -> dict[str, Any]:
        traces = self._recent_chat_traces(limit=max_traces)
        latest_compare = self._read_json(self.state_dir / "latest_trace_compare.json", {"status": "empty"})
        items = [self._grade_trace(trace, latest_compare=latest_compare) for trace in traces]
        passed = sum(1 for item in items if item.verdict == "pass")
        total = len(items)
        overall_status = "pass" if total and passed == total else "degraded"
        report_path = self._write_report(items, overall_status=overall_status, passed=passed, total=total)
        result = TranscriptGradeResult(
            updated_at=datetime.now(timezone.utc).isoformat(),
            overall_status=overall_status if total else "unknown",
            total_transcripts=total,
            passed_transcripts=passed,
            pass_rate=round((passed / total) if total else 0.0, 3),
            items=items,
            report_path=report_path,
        )
        payload = asdict(result)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "total_transcripts": 0,
                "passed_transcripts": 0,
                "pass_rate": 0.0,
                "items": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload = self._read_json(self.path, {})
        payload["path"] = str(self.path)
        return payload

    def _recent_chat_traces(self, *, limit: int) -> list[dict[str, Any]]:
        payload = self._read_json(self.state_dir / "live_execution_graph.json", {"recent_traces": []})
        traces = []
        for trace in payload.get("recent_traces", []):
            if str(trace.get("flow_id") or "") != "chat":
                continue
            if str(trace.get("trace_kind") or "") not in {"chat_turn", "request"}:
                continue
            if str(trace.get("status") or "") != "completed":
                continue
            traces.append(trace)
        traces.sort(key=lambda item: str(item.get("updated_at") or item.get("ended_at") or ""), reverse=True)
        return traces[:limit]

    def _grade_trace(self, trace: dict[str, Any], *, latest_compare: dict[str, Any]) -> TranscriptGradeItem:
        timeline = trace.get("timeline", [])
        step_path = [
            str(item.get("step") or "").upper()
            for item in timeline
            if str(item.get("step") or "").strip()
        ]
        response_message = self._response_message(trace)
        duration_seconds = self._duration_seconds(trace.get("started_at"), trace.get("ended_at"))
        compare_resolved = (
            latest_compare.get("status") == "ready"
            and latest_compare.get("after_trace_id") == trace.get("trace_id")
            and bool(latest_compare.get("resolved"))
        )
        checks = {
            "response_present": bool(response_message),
            "failure_free": not bool(trace.get("root_cause")),
            "step_coverage_ok": "ANALYSIS" in step_path and "REASONING" in step_path,
            "latency_ok": duration_seconds <= 90.0,
            "compare_resolved": compare_resolved or not bool(trace.get("root_cause")),
        }
        score = round(sum(1.0 for passed in checks.values() if passed) / len(checks), 3)
        verdict = "pass" if all(checks.values()) else "fail"
        return TranscriptGradeItem(
            trace_id=str(trace.get("trace_id") or "unknown"),
            flow_id=str(trace.get("flow_id") or "unknown"),
            status=str(trace.get("status") or "unknown"),
            duration_seconds=duration_seconds,
            response_present=checks["response_present"],
            failure_free=checks["failure_free"],
            step_coverage_ok=checks["step_coverage_ok"],
            latency_ok=checks["latency_ok"],
            compare_resolved=checks["compare_resolved"],
            score=score,
            verdict=verdict,
            note=self._note_for_trace(trace, checks),
        )

    def _response_message(self, trace: dict[str, Any]) -> str:
        for node in trace.get("nodes", []):
            if str(node.get("node_id") or "") == "response":
                return str(node.get("last_message") or "").strip()
        return str(trace.get("last_message") or "").strip()

    def _note_for_trace(self, trace: dict[str, Any], checks: dict[str, bool]) -> str:
        if not checks["failure_free"]:
            root = trace.get("root_cause") or {}
            return str(root.get("error_message") or root.get("error_type") or "trace_failed")
        missing = [name for name, passed in checks.items() if not passed and name != "failure_free"]
        if missing:
            return f"missing:{', '.join(missing)}"
        return "transcript_ok"

    def _duration_seconds(self, started_at: str | None, ended_at: str | None) -> float:
        if not started_at or not ended_at:
            return 0.0
        try:
            started = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
            ended = datetime.fromisoformat(str(ended_at).replace("Z", "+00:00"))
        except ValueError:
            return 0.0
        return round(max(0.0, (ended - started).total_seconds()), 3)

    def _write_report(self, items: list[TranscriptGradeItem], *, overall_status: str, passed: int, total: int) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.outputs_dir / f"transcript_grade_{run_id}.md"
        lines = [
            "# Transcript Grade",
            "",
            f"- Overall status: `{overall_status if total else 'unknown'}`",
            f"- Passed transcripts: `{passed}/{total}`",
            "",
        ]
        for item in items:
            lines.extend(
                [
                    f"## {item.trace_id}",
                    "",
                    f"- Verdict: `{item.verdict}`",
                    f"- Score: `{item.score}`",
                    f"- Status: `{item.status}`",
                    f"- Duration: `{item.duration_seconds}` seconds",
                    f"- Note: `{item.note}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _read_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return default
