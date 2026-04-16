from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def refresh_transcript_gate_from_artifacts(runtime_root: Path, *, max_traces: int = 8) -> dict[str, Any]:
    state_dir = runtime_root / "state"
    grade_path = state_dir / "latest_transcript_grade.json"
    grade = _read_json(grade_path)
    total = int(grade.get("total_transcripts") or len(grade.get("items") or []))
    passed = int(grade.get("passed_transcripts") or 0)
    status = str(grade.get("overall_status") or ("pass" if total > 0 and passed == total else "degraded"))
    payload = {
        "updated_at": _now(),
        "overall_status": status,
        "passed_transcripts": passed,
        "total_transcripts": total,
        "reason": "Reassessed from latest_transcript_grade.json.",
        "report_path": grade.get("report_path") or _latest_report(runtime_root / "outputs", "transcript_grade_*.md"),
        "path": str(state_dir / "latest_transcript_gate_check.json"),
        "max_traces": max_traces,
    }
    _write_json(Path(payload["path"]), payload)
    return payload


def refresh_promotion_gate_from_artifacts(runtime_root: Path) -> dict[str, Any]:
    state_dir = runtime_root / "state"
    decision_path = state_dir / "latest_promotion_decision.json"
    canary_path = state_dir / "latest_canary_state.json"
    decision = _read_json(decision_path)
    canary = _read_json(canary_path, default={})
    verdict = str(decision.get("verdict") or "unknown")
    canary_status = str(canary.get("status") or ("required" if decision.get("canary_required") else "idle"))
    payload = {
        "updated_at": _now(),
        "verdict": verdict,
        "reason": decision.get("reason") or "Reassessed from latest_promotion_decision.json.",
        "decision_id": decision.get("decision_id"),
        "candidate_id": decision.get("candidate_id"),
        "canary_status": canary_status,
        "canary_notes": canary.get("notes") or f"Latest verdict: {verdict}.",
        "decision_path": str(decision_path),
        "canary_path": str(canary_path),
        "path": str(state_dir / "latest_promotion_gate_check.json"),
        "report_path": _latest_report(runtime_root / "outputs", "promotion_decision_*.md"),
    }
    _write_json(Path(payload["path"]), payload)
    return payload


def _read_json(path: Path, *, default: dict[str, Any] | None = None) -> dict[str, Any]:
    if not path.exists():
        if default is not None:
            return dict(default)
        raise FileNotFoundError(f"Required artifact not found: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _latest_report(outputs_dir: Path, pattern: str) -> str | None:
    if not outputs_dir.exists():
        return None
    reports = sorted(outputs_dir.glob(pattern), key=lambda path: path.stat().st_mtime, reverse=True)
    return str(reports[0]) if reports else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
