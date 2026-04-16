from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_lifecycle import FAIL, PASS, VerificationCheck, classify_failure


ACTIVE_STATUSES = {"queued", "planning", "executing", "verifying"}
TERMINAL_STATUSES = {"completed", "failed", "blocked", "rolled_back", "replaced"}


@dataclass
class AutonomyTaskRecord:
    task_id: str
    idempotency_key: str
    goal: str
    owner_agent: str
    status: str
    risk_class: str
    run_id: str | None = None
    trace_id: str | None = None
    allowed_paths: list[str] = field(default_factory=list)
    denied_paths: list[str] = field(default_factory=list)
    input_artifacts: dict[str, str] = field(default_factory=dict)
    output_artifacts: dict[str, str] = field(default_factory=dict)
    verification_checks: list[VerificationCheck] = field(default_factory=list)
    verification_status: str | None = None
    failure_category: str | None = None
    failure_detail: str | None = None
    rollback_tier: str = "none"
    rollback_plan: str | None = None
    replay_policy: str = "skip"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AutonomyTaskQueue:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.queue_path = self.state_dir / "autonomy_task_queue.json"
        self.history_path = self.state_dir / "autonomy_task_history.jsonl"

    def enqueue(
        self,
        *,
        goal: str,
        owner_agent: str,
        run_id: str | None = None,
        trace_id: str | None = None,
        risk_class: str = "local_write",
        allowed_paths: list[str] | None = None,
        denied_paths: list[str] | None = None,
        input_artifacts: dict[str, str] | None = None,
        rollback_tier: str = "none",
        rollback_plan: str | None = None,
        replay_policy: str = "skip",
        idempotency_key: str | None = None,
    ) -> AutonomyTaskRecord:
        goal = str(goal or "").strip()
        owner_agent = str(owner_agent or "").strip() or "unknown"
        if not goal:
            raise ValueError("goal is required")
        records = self._read_records()
        key = idempotency_key or self._idempotency_key(
            goal=goal,
            owner_agent=owner_agent,
            risk_class=risk_class,
            allowed_paths=allowed_paths or [],
            input_artifacts=input_artifacts or {},
        )
        existing = self._find_active(records, key)
        if existing and replay_policy == "skip":
            self._append_history("duplicate_skip", existing)
            return existing
        if existing and replay_policy == "replace":
            existing.status = "replaced"
            existing.updated_at = self._now()
            self._append_history("replaced", existing)

        record = AutonomyTaskRecord(
            task_id=f"task-{self._now_token()}-{len(records) + 1}",
            idempotency_key=key,
            goal=goal,
            owner_agent=owner_agent,
            status="queued",
            risk_class=str(risk_class or "local_write"),
            run_id=run_id,
            trace_id=trace_id,
            allowed_paths=allowed_paths or [],
            denied_paths=denied_paths or [],
            input_artifacts=input_artifacts or {},
            rollback_tier=str(rollback_tier or "none"),
            rollback_plan=rollback_plan,
            replay_policy=str(replay_policy or "skip"),
        )
        records = [item for item in records if item.task_id != record.task_id]
        records.append(record)
        self._write_records(records)
        self._append_history("queued", record)
        return record

    def transition(self, task_id: str, status: str, *, detail: str | None = None) -> AutonomyTaskRecord:
        status = str(status or "").strip()
        if status in {"completed", "failed"}:
            raise ValueError("Use complete() or fail() for terminal task status so verification/failure fields are recorded.")
        allowed_statuses = ACTIVE_STATUSES | {"blocked", "rolled_back", "replaced"}
        if status not in allowed_statuses:
            raise ValueError(f"Unsupported task status: {status}")
        records = self._read_records()
        record = self._require_record(records, task_id)
        record.status = status
        record.updated_at = self._now()
        if detail:
            record.failure_detail = detail
        self._write_records(records)
        self._append_history(status, record)
        return record

    def complete(
        self,
        task_id: str,
        *,
        verification_checks: list[VerificationCheck],
        output_artifacts: dict[str, str] | None = None,
    ) -> AutonomyTaskRecord:
        if not verification_checks:
            raise ValueError("verification_checks are required before completing an autonomy task")
        records = self._read_records()
        record = self._require_record(records, task_id)
        record.status = "completed" if all(check.status == PASS for check in verification_checks) else "failed"
        record.output_artifacts = output_artifacts or {}
        record.verification_checks = verification_checks
        record.verification_status = PASS if record.status == "completed" else FAIL
        record.failure_category = None if record.status == "completed" else "verification_failed"
        record.failure_detail = None if record.status == "completed" else "One or more verification checks failed."
        record.updated_at = self._now()
        self._write_records(records)
        self._append_history(record.status, record)
        return record

    def fail(self, task_id: str, *, message: str, error: Any | None = None) -> AutonomyTaskRecord:
        records = self._read_records()
        record = self._require_record(records, task_id)
        record.status = "failed"
        record.failure_category = classify_failure(status="failed", message=message, error=error)
        record.failure_detail = str(error or message or record.failure_category)
        record.updated_at = self._now()
        self._write_records(records)
        self._append_history("failed", record)
        return record

    def list_records(self) -> list[AutonomyTaskRecord]:
        return self._read_records()

    def _read_records(self) -> list[AutonomyTaskRecord]:
        if not self.queue_path.exists():
            return []
        try:
            payload = json.loads(self.queue_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return []
        items = payload.get("items", []) if isinstance(payload, dict) else []
        return [self._coerce_record(item) for item in items if isinstance(item, dict)]

    def _write_records(self, records: list[AutonomyTaskRecord]) -> None:
        self.queue_path.parent.mkdir(parents=True, exist_ok=True)
        self.queue_path.write_text(
            json.dumps(
                {
                    "updated_at": self._now(),
                    "items": [asdict(record) for record in records if record.status not in TERMINAL_STATUSES],
                    "terminal_count": sum(1 for record in records if record.status in TERMINAL_STATUSES),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _append_history(self, event: str, record: AutonomyTaskRecord) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"event": event, "event_at": self._now(), **asdict(record)}
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _find_active(self, records: list[AutonomyTaskRecord], idempotency_key: str) -> AutonomyTaskRecord | None:
        return next(
            (
                record
                for record in records
                if record.idempotency_key == idempotency_key and record.status in ACTIVE_STATUSES
            ),
            None,
        )

    def _require_record(self, records: list[AutonomyTaskRecord], task_id: str) -> AutonomyTaskRecord:
        record = next((item for item in records if item.task_id == task_id), None)
        if record is None:
            raise KeyError(task_id)
        return record

    def _coerce_record(self, payload: dict[str, Any]) -> AutonomyTaskRecord:
        return AutonomyTaskRecord(
            task_id=str(payload.get("task_id") or "task-missing"),
            idempotency_key=str(payload.get("idempotency_key") or "missing"),
            goal=str(payload.get("goal") or ""),
            owner_agent=str(payload.get("owner_agent") or "unknown"),
            status=str(payload.get("status") or "queued"),
            risk_class=str(payload.get("risk_class") or "local_write"),
            run_id=payload.get("run_id"),
            trace_id=payload.get("trace_id"),
            allowed_paths=[str(item) for item in payload.get("allowed_paths", [])],
            denied_paths=[str(item) for item in payload.get("denied_paths", [])],
            input_artifacts={str(key): str(value) for key, value in (payload.get("input_artifacts") or {}).items()},
            output_artifacts={str(key): str(value) for key, value in (payload.get("output_artifacts") or {}).items()},
            verification_checks=[
                VerificationCheck(
                    name=str(item.get("name") or "unknown"),
                    status=str(item.get("status") or "unknown"),
                    detail=str(item.get("detail") or ""),
                    path=item.get("path"),
                )
                for item in payload.get("verification_checks", [])
                if isinstance(item, dict)
            ],
            verification_status=payload.get("verification_status"),
            failure_category=payload.get("failure_category"),
            failure_detail=payload.get("failure_detail"),
            rollback_tier=str(payload.get("rollback_tier") or "none"),
            rollback_plan=payload.get("rollback_plan"),
            replay_policy=str(payload.get("replay_policy") or "skip"),
            created_at=str(payload.get("created_at") or self._now()),
            updated_at=str(payload.get("updated_at") or self._now()),
        )

    def _idempotency_key(
        self,
        *,
        goal: str,
        owner_agent: str,
        risk_class: str,
        allowed_paths: list[str],
        input_artifacts: dict[str, str],
    ) -> str:
        payload = json.dumps(
            {
                "goal": goal,
                "owner_agent": owner_agent,
                "risk_class": risk_class,
                "allowed_paths": sorted(allowed_paths),
                "input_artifacts": sorted(input_artifacts.items()),
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _now_token(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
