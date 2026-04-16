from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class AutonomyOutcomeItem:
    run_id: str
    status: str
    final_mode: str | None
    trigger_source: str | None
    duration_seconds: float
    preflight_ok: bool
    error_free: bool
    reports_present: bool
    final_mode_ok: bool
    duration_ok: bool
    score: float
    verdict: str
    note: str


@dataclass
class AutonomyOutcomeGradeResult:
    updated_at: str
    overall_status: str
    total_runs: int
    passed_runs: int
    pass_rate: float
    items: list[AutonomyOutcomeItem]
    report_path: str


class AutonomyOutcomeGradeRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_autonomy_outcome_grade.json"
        self.history_path = self.state_dir / "autonomy_run_history.jsonl"

    def run(self, *, max_runs: int = 6) -> dict[str, Any]:
        runs = self._recent_runs(limit=max_runs)
        items = [self._grade_run(run) for run in runs]
        passed = sum(1 for item in items if item.verdict == "pass")
        total = len(items)
        overall_status = "pass" if total and (passed / total) >= 0.8 else "degraded"
        report_path = self._write_report(items, overall_status=overall_status if total else "unknown", passed=passed, total=total)
        result = AutonomyOutcomeGradeResult(
            updated_at=datetime.now(timezone.utc).isoformat(),
            overall_status=overall_status if total else "unknown",
            total_runs=total,
            passed_runs=passed,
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
                "total_runs": 0,
                "passed_runs": 0,
                "pass_rate": 0.0,
                "items": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload = self._read_json(self.path, {})
        payload["path"] = str(self.path)
        return payload

    def _recent_runs(self, *, limit: int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if self.history_path.exists():
            for raw_line in self.history_path.read_text(encoding="utf-8", errors="replace").splitlines():
                if not raw_line.strip():
                    continue
                try:
                    payload = json.loads(raw_line)
                except json.JSONDecodeError:
                    continue
                items.append(payload)
        if not items:
            current = self._read_json(self.state_dir / "autonomy_run_status.json", {})
            if str(current.get("status") or "") in {"completed", "failed", "blocked", "interrupted"}:
                items.append(current)
        items.sort(key=lambda item: str(item.get("finished_at") or item.get("started_at") or ""), reverse=True)
        return items[:limit]

    def _grade_run(self, run: dict[str, Any]) -> AutonomyOutcomeItem:
        status = str(run.get("status") or "unknown")
        final_mode = run.get("final_mode")
        duration_seconds = self._duration_seconds(run.get("started_at"), run.get("finished_at"))
        preflight_ok = str(run.get("preflight_status") or "") == "healthy"
        error_free = not bool(run.get("error"))
        reports_present = self._reports_present(run, final_mode=final_mode)
        final_mode_ok = str(final_mode or "") in {"research", "upgrade", "self_upgrade"}
        duration_ok = duration_seconds > 0.0 and duration_seconds <= 1800.0
        checks = {
            "terminal_ok": status == "completed",
            "preflight_ok": preflight_ok,
            "error_free": error_free,
            "reports_present": reports_present,
            "final_mode_ok": final_mode_ok,
            "duration_ok": duration_ok,
        }
        score = round(sum(1.0 for passed in checks.values() if passed) / len(checks), 3)
        verdict = "pass" if checks["terminal_ok"] and score >= 0.833 else "fail"
        return AutonomyOutcomeItem(
            run_id=str(run.get("run_id") or "unknown"),
            status=status,
            final_mode=str(final_mode) if final_mode is not None else None,
            trigger_source=run.get("trigger_source"),
            duration_seconds=duration_seconds,
            preflight_ok=preflight_ok,
            error_free=error_free,
            reports_present=reports_present,
            final_mode_ok=final_mode_ok,
            duration_ok=duration_ok,
            score=score,
            verdict=verdict,
            note=self._note_for_run(run, checks),
        )

    def _reports_present(self, run: dict[str, Any], *, final_mode: str | None) -> bool:
        if not run.get("autonomy_state_path"):
            return False
        if str(final_mode or "") == "research":
            return bool(run.get("research_pulse_report_path"))
        if str(final_mode or "") in {"upgrade", "self_upgrade"}:
            return bool(run.get("self_upgrade_report_path"))
        return True

    def _note_for_run(self, run: dict[str, Any], checks: dict[str, bool]) -> str:
        if not checks["terminal_ok"]:
            return str(run.get("message") or run.get("status") or "autonomy_not_completed")
        missing = [name for name, passed in checks.items() if not passed and name != "terminal_ok"]
        if missing:
            return f"missing:{', '.join(missing)}"
        return "autonomy_outcome_ok"

    def _duration_seconds(self, started_at: str | None, finished_at: str | None) -> float:
        if not started_at or not finished_at:
            return 0.0
        try:
            started = datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
            finished = datetime.fromisoformat(str(finished_at).replace("Z", "+00:00"))
        except ValueError:
            return 0.0
        return round(max(0.0, (finished - started).total_seconds()), 3)

    def _write_report(self, items: list[AutonomyOutcomeItem], *, overall_status: str, passed: int, total: int) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.outputs_dir / f"autonomy_outcome_grade_{run_id}.md"
        lines = [
            "# Autonomy Outcome Grade",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Passed runs: `{passed}/{total}`",
            "",
        ]
        for item in items:
            lines.extend(
                [
                    f"## {item.run_id}",
                    "",
                    f"- Verdict: `{item.verdict}`",
                    f"- Score: `{item.score}`",
                    f"- Status: `{item.status}`",
                    f"- Final mode: `{item.final_mode or 'unknown'}`",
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
