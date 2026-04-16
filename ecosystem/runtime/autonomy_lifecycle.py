from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PASS = "pass"
WARN = "warn"
FAIL = "fail"


@dataclass
class VerificationCheck:
    name: str
    status: str
    detail: str
    path: str | None = None


@dataclass
class AutonomyLifecycleRecord:
    updated_at: str
    run_id: str | None
    trace_id: str | None
    trigger_source: str | None
    status: str
    lifecycle_stage: str
    verification_status: str
    failure_category: str | None
    failure_detail: str | None
    checks: list[VerificationCheck] = field(default_factory=list)
    artifacts: dict[str, str | None] = field(default_factory=dict)


def build_autonomy_lifecycle_record(status_payload: dict[str, Any], result: Any | None = None) -> AutonomyLifecycleRecord:
    status = str(status_payload.get("status") or "unknown")
    checks = _verification_checks(status_payload, result)
    verification_status = _rollup_checks(checks)
    failure_category = classify_failure(
        status=status,
        message=str(status_payload.get("message") or ""),
        error=status_payload.get("error"),
        preflight_status=status_payload.get("preflight_status"),
        recovery_action=status_payload.get("recovery_action"),
        verification_status=verification_status,
    )
    return AutonomyLifecycleRecord(
        updated_at=datetime.now(timezone.utc).isoformat(),
        run_id=status_payload.get("run_id"),
        trace_id=status_payload.get("trace_id"),
        trigger_source=status_payload.get("trigger_source"),
        status=status,
        lifecycle_stage=_stage_for_status(status),
        verification_status=verification_status,
        failure_category=failure_category,
        failure_detail=_failure_detail(status_payload, failure_category),
        checks=checks,
        artifacts=_artifact_paths(status_payload, result),
    )


def write_autonomy_lifecycle_record(record: AutonomyLifecycleRecord, *, state_dir: Path) -> str:
    state_dir.mkdir(parents=True, exist_ok=True)
    latest_path = state_dir / "latest_autonomy_lifecycle.json"
    history_path = state_dir / "autonomy_lifecycle_history.jsonl"
    payload = asdict(record)
    latest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    with history_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return str(latest_path)


def read_latest_lifecycle_status(state_dir: Path) -> str:
    path = state_dir / "latest_autonomy_lifecycle.json"
    if not path.exists():
        return "missing"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unknown"
    return str(payload.get("verification_status") or "unknown")


def classify_failure(
    *,
    status: str,
    message: str = "",
    error: Any | None = None,
    preflight_status: Any | None = None,
    recovery_action: Any | None = None,
    verification_status: str | None = None,
) -> str | None:
    normalized_status = str(status or "").lower()
    text = " ".join(
        str(item or "")
        for item in (message, error, preflight_status, recovery_action)
    ).lower()
    if normalized_status == "completed":
        return "verification_failed" if verification_status == FAIL else None
    if normalized_status == "blocked":
        return "preflight_blocked"
    if normalized_status == "deferred":
        return "policy_deferred"
    if normalized_status == "interrupted":
        if "heartbeat" in text:
            return "timeout"
        return "interrupted"
    if "permission denied" in text or "access is denied" in text:
        return "permission_denied"
    if "docker" in text and ("unavailable" in text or "denied" in text or "daemon" in text):
        return "sandbox_unavailable"
    if "no module named" in text or "module" in text and "resource" in text:
        return "dependency_missing"
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "model" in text or "ollama" in text or "llm" in text:
        return "model_runtime"
    if normalized_status == "failed":
        return "unknown_exception"
    return None


def _verification_checks(status_payload: dict[str, Any], result: Any | None) -> list[VerificationCheck]:
    status = str(status_payload.get("status") or "unknown")
    if status in {"blocked", "deferred"}:
        return [
            VerificationCheck(
                name="terminal_state",
                status=WARN,
                detail=f"Run ended before execution because status is {status}.",
            )
        ]
    if status in {"failed", "interrupted"}:
        return [
            VerificationCheck(
                name="terminal_state",
                status=FAIL,
                detail=f"Run did not complete. Status is {status}.",
            )
        ]

    checks: list[VerificationCheck] = [
        VerificationCheck(
            name="final_mode",
            status=PASS if str(status_payload.get("final_mode") or "") in {"research", "self_upgrade"} else FAIL,
            detail="Final mode is recorded." if status_payload.get("final_mode") else "Final mode is missing.",
        )
    ]
    final_mode = str(status_payload.get("final_mode") or "")
    for name in (
        "autonomy_state_path",
        "self_upgrade_report_path",
        "research_pulse_report_path",
    ):
        raw_path = _value_from_status_or_result(status_payload, result, name)
        if not raw_path:
            if name == "self_upgrade_report_path":
                checks.append(
                    VerificationCheck(
                        name=name,
                        status=PASS if final_mode != "self_upgrade" else FAIL,
                        detail="Self-upgrade report is absent because the run may have stayed in research mode.",
                    )
                )
            else:
                checks.append(VerificationCheck(name=name, status=FAIL, detail=f"{name} is missing."))
            continue
        path = Path(str(raw_path))
        checks.append(
            VerificationCheck(
                name=name,
                status=PASS if path.exists() else FAIL,
                detail=f"{name} exists." if path.exists() else f"{name} does not exist on disk.",
                path=str(path),
            )
        )
    return checks


def _rollup_checks(checks: list[VerificationCheck]) -> str:
    if any(check.status == FAIL for check in checks):
        return FAIL
    if any(check.status == WARN for check in checks):
        return WARN
    return PASS


def _stage_for_status(status: str) -> str:
    mapping = {
        "idle": "idle",
        "deferred": "queued",
        "blocked": "preflight",
        "running": "executing",
        "completed": "verifying",
        "failed": "failed",
        "interrupted": "interrupted",
    }
    return mapping.get(str(status or "").lower(), "unknown")


def _failure_detail(status_payload: dict[str, Any], failure_category: str | None) -> str | None:
    if not failure_category:
        return None
    for key in ("error", "message", "recovery_action", "preflight_status"):
        value = status_payload.get(key)
        if value:
            return str(value)
    return failure_category


def _artifact_paths(status_payload: dict[str, Any], result: Any | None) -> dict[str, str | None]:
    keys = (
        "autonomy_state_path",
        "self_upgrade_report_path",
        "research_pulse_report_path",
        "preflight_status_path",
    )
    return {key: _value_from_status_or_result(status_payload, result, key) for key in keys}


def _value_from_status_or_result(status_payload: dict[str, Any], result: Any | None, name: str) -> str | None:
    value = status_payload.get(name)
    if value:
        return str(value)
    if result is not None:
        result_value = getattr(result, name, None)
        if result_value:
            return str(result_value)
    return None
