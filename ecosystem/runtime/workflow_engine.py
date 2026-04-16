from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_lifecycle import VerificationCheck, classify_failure
from ecosystem.runtime.task_lifecycle import AutonomyTaskQueue


WORKFLOW_ACTIVE_STATUSES = {"queued", "running"}
WORKFLOW_TERMINAL_STATUSES = {"completed", "failed", "blocked", "rolled_back", "replaced"}
STEP_ACTIVE_STATUSES = {"planning", "executing", "verifying"}
STEP_READY_STATUSES = {"ready"}
STEP_WAITING_STATUSES = {"queued"}
STEP_TERMINAL_STATUSES = {"completed", "failed", "blocked", "rolled_back", "replaced"}


@dataclass
class WorkflowStepRecord:
    step_id: str
    goal: str
    owner_agent: str
    status: str
    depends_on: list[str] = field(default_factory=list)
    risk_class: str = "local_write"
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
    task_id: str | None = None
    idempotency_key: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class WorkflowRecord:
    workflow_id: str
    goal: str
    owner_agent: str
    status: str
    steps: list[WorkflowStepRecord]
    run_id: str | None = None
    trace_id: str | None = None
    current_step_id: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AutonomyWorkflowEngine:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        task_queue: AutonomyTaskQueue | None = None,
    ) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.queue_path = self.state_dir / "autonomy_workflow_queue.json"
        self.history_path = self.state_dir / "autonomy_workflow_history.jsonl"
        self.task_queue = task_queue or AutonomyTaskQueue(state_dir=self.state_dir)

    def create_workflow(
        self,
        *,
        goal: str,
        owner_agent: str,
        steps: list[dict[str, Any]],
        run_id: str | None = None,
        trace_id: str | None = None,
        workflow_id: str | None = None,
    ) -> WorkflowRecord:
        goal = str(goal or "").strip()
        owner_agent = str(owner_agent or "").strip() or "unknown"
        if not goal:
            raise ValueError("goal is required")
        if not steps:
            raise ValueError("steps are required")

        records = self._read_records()
        resolved_workflow_id = str(workflow_id or "").strip() or f"workflow-{self._now_token()}-{len(records) + 1}"
        if self.get_workflow(resolved_workflow_id) is not None:
            raise ValueError(f"workflow_id already exists: {resolved_workflow_id}")

        step_records = self._build_steps(
            workflow_id=resolved_workflow_id,
            workflow_owner=owner_agent,
            step_payloads=steps,
        )
        record = WorkflowRecord(
            workflow_id=resolved_workflow_id,
            goal=goal,
            owner_agent=owner_agent,
            status="queued",
            steps=step_records,
            run_id=run_id,
            trace_id=trace_id,
        )
        self._refresh_ready_steps(record)
        self._refresh_workflow_status(record)
        records.append(record)
        self._write_records(records)
        self._append_history("workflow_created", record)
        return record

    def list_records(self) -> list[WorkflowRecord]:
        return self._read_records()

    def get_workflow(self, workflow_id: str) -> WorkflowRecord | None:
        workflow_id = str(workflow_id or "").strip()
        if not workflow_id:
            return None
        records = self._read_records()
        active = next((item for item in records if item.workflow_id == workflow_id), None)
        if active is not None:
            return active
        return self._read_latest_history_record(workflow_id)

    def start_step(
        self,
        workflow_id: str,
        *,
        step_id: str | None = None,
        detail: str | None = None,
    ) -> WorkflowRecord:
        records = self._read_records()
        record = self._require_workflow(records, workflow_id)
        self._ensure_workflow_mutable(record)
        self._ensure_no_other_active_step(record, step_id=step_id)
        step = self._select_ready_step(record, step_id=step_id)

        task = self.task_queue.enqueue(
            goal=step.goal,
            owner_agent=step.owner_agent,
            run_id=record.run_id,
            trace_id=record.trace_id,
            risk_class=step.risk_class,
            allowed_paths=step.allowed_paths,
            denied_paths=step.denied_paths,
            input_artifacts=step.input_artifacts,
            rollback_tier=step.rollback_tier,
            rollback_plan=step.rollback_plan,
            replay_policy=step.replay_policy,
            idempotency_key=step.idempotency_key or self._step_idempotency_key(record, step),
        )
        task = self.task_queue.transition(
            task.task_id,
            "planning",
            detail=detail or f"Workflow step started: {record.workflow_id}:{step.step_id}",
        )

        step.task_id = task.task_id
        step.idempotency_key = task.idempotency_key
        step.status = task.status
        step.updated_at = self._now()
        record.updated_at = self._now()
        self._refresh_workflow_status(record)
        self._write_records(records)
        self._append_history("step_started", record, step_id=step.step_id)
        return record

    def transition_step(
        self,
        workflow_id: str,
        step_id: str,
        *,
        status: str,
        detail: str | None = None,
    ) -> WorkflowRecord:
        status = str(status or "").strip()
        allowed_statuses = STEP_ACTIVE_STATUSES | {"blocked", "rolled_back", "replaced"}
        if status not in allowed_statuses:
            raise ValueError(f"Unsupported workflow step status: {status}")

        records = self._read_records()
        record = self._require_workflow(records, workflow_id)
        self._ensure_workflow_mutable(record)
        step = self._require_step(record, step_id)
        if not step.task_id:
            raise ValueError(f"Workflow step `{step_id}` has not been started yet.")
        if status in STEP_ACTIVE_STATUSES:
            self._ensure_no_other_active_step(record, step_id=step_id)

        task = self.task_queue.transition(step.task_id, status, detail=detail)
        step.status = task.status
        step.failure_detail = detail or step.failure_detail
        if status in STEP_TERMINAL_STATUSES - {"completed"}:
            step.failure_category = classify_failure(status=status, message=detail or status) or status
        step.updated_at = self._now()
        record.updated_at = self._now()
        self._refresh_workflow_status(record)
        self._write_records(records)
        self._append_history("step_transitioned", record, step_id=step.step_id)
        return record

    def complete_step(
        self,
        workflow_id: str,
        step_id: str,
        *,
        verification_checks: list[VerificationCheck],
        output_artifacts: dict[str, str] | None = None,
    ) -> WorkflowRecord:
        if not verification_checks:
            raise ValueError("verification_checks are required before completing a workflow step")

        records = self._read_records()
        record = self._require_workflow(records, workflow_id)
        self._ensure_workflow_mutable(record)
        step = self._require_step(record, step_id)
        if not step.task_id:
            raise ValueError(f"Workflow step `{step_id}` has not been started yet.")

        task = self.task_queue.complete(
            step.task_id,
            verification_checks=verification_checks,
            output_artifacts=output_artifacts,
        )
        step.status = task.status
        step.output_artifacts = dict(task.output_artifacts or {})
        step.verification_checks = verification_checks
        step.verification_status = task.verification_status
        step.failure_category = task.failure_category
        step.failure_detail = task.failure_detail
        step.updated_at = self._now()

        if task.status == "completed":
            self._refresh_ready_steps(record)
        record.updated_at = self._now()
        self._refresh_workflow_status(record)
        self._write_records(records)
        event = "workflow_completed" if record.status == "completed" else "step_completed"
        self._append_history(event, record, step_id=step.step_id)
        return record

    def fail_step(
        self,
        workflow_id: str,
        step_id: str,
        *,
        message: str,
        error: Any | None = None,
    ) -> WorkflowRecord:
        records = self._read_records()
        record = self._require_workflow(records, workflow_id)
        self._ensure_workflow_mutable(record)
        step = self._require_step(record, step_id)
        if not step.task_id:
            raise ValueError(f"Workflow step `{step_id}` has not been started yet.")

        task = self.task_queue.fail(step.task_id, message=message, error=error)
        step.status = task.status
        step.failure_category = task.failure_category
        step.failure_detail = task.failure_detail
        step.updated_at = self._now()
        record.updated_at = self._now()
        self._refresh_workflow_status(record)
        self._write_records(records)
        self._append_history("workflow_failed" if record.status == "failed" else "step_failed", record, step_id=step.step_id)
        return record

    def _read_records(self) -> list[WorkflowRecord]:
        if not self.queue_path.exists():
            return []
        try:
            payload = json.loads(self.queue_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return []
        items = payload.get("items", []) if isinstance(payload, dict) else []
        return [self._coerce_record(item) for item in items if isinstance(item, dict)]

    def _write_records(self, records: list[WorkflowRecord]) -> None:
        self.queue_path.parent.mkdir(parents=True, exist_ok=True)
        self.queue_path.write_text(
            json.dumps(
                {
                    "updated_at": self._now(),
                    "items": [asdict(record) for record in records if record.status not in WORKFLOW_TERMINAL_STATUSES],
                    "terminal_count": sum(1 for record in records if record.status in WORKFLOW_TERMINAL_STATUSES),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def _append_history(self, event: str, record: WorkflowRecord, *, step_id: str | None = None) -> None:
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "event": event,
            "event_at": self._now(),
            "workflow_id": record.workflow_id,
            "step_id": step_id,
            "workflow": asdict(record),
        }
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _read_latest_history_record(self, workflow_id: str) -> WorkflowRecord | None:
        if not self.history_path.exists():
            return None
        latest_payload: dict[str, Any] | None = None
        try:
            with self.history_path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    try:
                        payload = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if str(payload.get("workflow_id") or "") == workflow_id and isinstance(payload.get("workflow"), dict):
                        latest_payload = payload["workflow"]
        except OSError:
            return None
        return self._coerce_record(latest_payload) if latest_payload else None

    def _build_steps(
        self,
        *,
        workflow_id: str,
        workflow_owner: str,
        step_payloads: list[dict[str, Any]],
    ) -> list[WorkflowStepRecord]:
        prepared: list[tuple[str, dict[str, Any]]] = []
        known_step_ids: set[str] = set()
        for index, payload in enumerate(step_payloads, start=1):
            if not isinstance(payload, dict):
                raise ValueError("workflow steps must be objects")
            step_id = str(payload.get("step_id") or f"step-{index}").strip()
            if not step_id:
                raise ValueError("step_id is required")
            if step_id in known_step_ids:
                raise ValueError(f"Duplicate workflow step_id: {step_id}")
            known_step_ids.add(step_id)
            prepared.append((step_id, payload))

        steps: list[WorkflowStepRecord] = []
        for step_id, payload in prepared:
            goal = str(payload.get("goal") or payload.get("title") or "").strip()
            if not goal:
                raise ValueError("step goal is required")
            depends_on = [str(item).strip() for item in payload.get("depends_on", []) if str(item).strip()]
            if step_id in depends_on:
                raise ValueError(f"Workflow step `{step_id}` cannot depend on itself.")
            missing = [item for item in depends_on if item not in known_step_ids]
            if missing:
                raise ValueError(f"Unknown depends_on step: {missing[0]}")
            step = WorkflowStepRecord(
                step_id=step_id,
                goal=goal,
                owner_agent=str(payload.get("owner_agent") or workflow_owner).strip() or workflow_owner,
                status="ready" if not depends_on else "queued",
                depends_on=depends_on,
                risk_class=str(payload.get("risk_class") or "local_write"),
                allowed_paths=[str(item) for item in payload.get("allowed_paths", [])],
                denied_paths=[str(item) for item in payload.get("denied_paths", [])],
                input_artifacts={str(key): str(value) for key, value in (payload.get("input_artifacts") or {}).items()},
                rollback_tier=str(payload.get("rollback_tier") or "none"),
                rollback_plan=payload.get("rollback_plan"),
                replay_policy=str(payload.get("replay_policy") or "skip"),
                idempotency_key=str(payload.get("idempotency_key") or "").strip() or None,
            )
            if step.idempotency_key is None:
                step.idempotency_key = self._step_idempotency_key_from_values(
                    workflow_id=workflow_id,
                    step_id=step_id,
                    goal=goal,
                    owner_agent=step.owner_agent,
                )
            steps.append(step)
        return steps

    def _require_workflow(self, records: list[WorkflowRecord], workflow_id: str) -> WorkflowRecord:
        resolved = str(workflow_id or "").strip()
        record = next((item for item in records if item.workflow_id == resolved), None)
        if record is None:
            history_record = self._read_latest_history_record(resolved)
            if history_record is not None:
                raise ValueError(f"Workflow `{resolved}` is already terminal with status `{history_record.status}`.")
            raise KeyError(resolved)
        return record

    def _require_step(self, record: WorkflowRecord, step_id: str) -> WorkflowStepRecord:
        resolved = str(step_id or "").strip()
        step = next((item for item in record.steps if item.step_id == resolved), None)
        if step is None:
            raise KeyError(resolved)
        return step

    def _select_ready_step(self, record: WorkflowRecord, *, step_id: str | None) -> WorkflowStepRecord:
        self._refresh_ready_steps(record)
        if step_id:
            step = self._require_step(record, step_id)
            if step.status in STEP_WAITING_STATUSES:
                raise ValueError(f"Workflow step `{step_id}` is still waiting on dependencies.")
            if step.status not in STEP_READY_STATUSES:
                raise ValueError(f"Workflow step `{step_id}` is not ready to start.")
            return step
        step = next((item for item in record.steps if item.status in STEP_READY_STATUSES), None)
        if step is None:
            raise ValueError("No ready workflow step is available to start.")
        return step

    def _ensure_no_other_active_step(self, record: WorkflowRecord, *, step_id: str | None) -> None:
        for step in record.steps:
            if step.status not in STEP_ACTIVE_STATUSES:
                continue
            if step_id and step.step_id == step_id:
                continue
            raise ValueError(f"Workflow already has an active step: {step.step_id}")

    def _ensure_workflow_mutable(self, record: WorkflowRecord) -> None:
        if record.status in WORKFLOW_TERMINAL_STATUSES:
            raise ValueError(f"Workflow `{record.workflow_id}` is already terminal with status `{record.status}`.")

    def _refresh_ready_steps(self, record: WorkflowRecord) -> None:
        completed = {step.step_id for step in record.steps if step.status == "completed"}
        for step in record.steps:
            if step.status not in STEP_WAITING_STATUSES:
                continue
            if all(dependency in completed for dependency in step.depends_on):
                step.status = "ready"
                step.updated_at = self._now()

    def _refresh_workflow_status(self, record: WorkflowRecord) -> None:
        active_step = next((step for step in record.steps if step.status in STEP_ACTIVE_STATUSES), None)
        record.current_step_id = active_step.step_id if active_step is not None else None

        if all(step.status == "completed" for step in record.steps):
            record.status = "completed"
            return
        if any(step.status == "failed" for step in record.steps):
            record.status = "failed"
            return
        if any(step.status == "blocked" for step in record.steps):
            record.status = "blocked"
            return
        if any(step.status == "rolled_back" for step in record.steps):
            record.status = "rolled_back"
            return
        if any(step.status == "replaced" for step in record.steps):
            record.status = "replaced"
            return
        if any(step.status in STEP_ACTIVE_STATUSES for step in record.steps) or any(
            step.status == "completed" for step in record.steps
        ):
            record.status = "running"
            return
        record.status = "queued"

    def _coerce_record(self, payload: dict[str, Any] | None) -> WorkflowRecord:
        if not isinstance(payload, dict):
            raise ValueError("workflow payload is required")
        return WorkflowRecord(
            workflow_id=str(payload.get("workflow_id") or "workflow-missing"),
            goal=str(payload.get("goal") or ""),
            owner_agent=str(payload.get("owner_agent") or "unknown"),
            status=str(payload.get("status") or "queued"),
            steps=[
                self._coerce_step(item)
                for item in payload.get("steps", [])
                if isinstance(item, dict)
            ],
            run_id=payload.get("run_id"),
            trace_id=payload.get("trace_id"),
            current_step_id=payload.get("current_step_id"),
            created_at=str(payload.get("created_at") or self._now()),
            updated_at=str(payload.get("updated_at") or self._now()),
        )

    def _coerce_step(self, payload: dict[str, Any]) -> WorkflowStepRecord:
        return WorkflowStepRecord(
            step_id=str(payload.get("step_id") or "step-missing"),
            goal=str(payload.get("goal") or ""),
            owner_agent=str(payload.get("owner_agent") or "unknown"),
            status=str(payload.get("status") or "queued"),
            depends_on=[str(item) for item in payload.get("depends_on", [])],
            risk_class=str(payload.get("risk_class") or "local_write"),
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
            task_id=payload.get("task_id"),
            idempotency_key=payload.get("idempotency_key"),
            created_at=str(payload.get("created_at") or self._now()),
            updated_at=str(payload.get("updated_at") or self._now()),
        )

    def _step_idempotency_key(self, record: WorkflowRecord, step: WorkflowStepRecord) -> str:
        return self._step_idempotency_key_from_values(
            workflow_id=record.workflow_id,
            step_id=step.step_id,
            goal=step.goal,
            owner_agent=step.owner_agent,
        )

    def _step_idempotency_key_from_values(
        self,
        *,
        workflow_id: str,
        step_id: str,
        goal: str,
        owner_agent: str,
    ) -> str:
        payload = json.dumps(
            {
                "workflow_id": workflow_id,
                "step_id": step_id,
                "goal": goal,
                "owner_agent": owner_agent,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _now_token(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
