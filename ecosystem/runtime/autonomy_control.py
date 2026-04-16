from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ecosystem.config import get_settings
from ecosystem.evolution import ResearchSelfEvolutionModule
from ecosystem.evals import AutonomyOutcomeGradeRunner
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import generate_trace_id, trace_scope
from ecosystem.runtime.autonomy_lifecycle import (
    PASS,
    FAIL,
    VerificationCheck,
    build_autonomy_lifecycle_record,
    write_autonomy_lifecycle_record,
)
from ecosystem.runtime.preflight import RuntimePreflightManager
from ecosystem.runtime.workflow_engine import AutonomyWorkflowEngine
from ecosystem.self_upgrade.autonomy import AutonomousEvolutionManager  # compatibility import for patch sites


DEFAULT_AUTONOMY_GOALS = ["AI", "Marketing", "Toan hoc"]
AUTONOMY_WORKFLOW_STEP_DEFINITIONS = [
    ("runtime_compute", "Assess runtime compute profile and LAB readiness."),
    ("research_intake", "Collect research pulse and normalize method registry."),
    ("self_audit", "Run self audit and write deferred backlog."),
    ("upgrade_or_research", "Execute self-upgrade if ready, otherwise switch to research agenda."),
    ("finalize_state", "Persist autonomy state and finalize the autonomy cycle."),
]


@dataclass
class AutonomyRunStatus:
    status: str = "idle"
    run_id: str | None = None
    trace_id: str | None = None
    goals: list[str] = field(default_factory=list)
    allow_promotion: bool = True
    started_at: str | None = None
    finished_at: str | None = None
    final_mode: str | None = None
    autonomy_state_path: str | None = None
    self_upgrade_report_path: str | None = None
    research_pulse_report_path: str | None = None
    message: str = "Idle"
    error: str | None = None
    attempt_count: int = 0
    last_heartbeat_at: str | None = None
    preflight_status: str | None = None
    preflight_status_path: str | None = None
    recovery_action: str | None = None
    trigger_source: str | None = None
    lifecycle_stage: str = "idle"
    verification_status: str | None = None
    failure_category: str | None = None
    lifecycle_record_path: str | None = None
    workflow_id: str | None = None
    workflow_status: str | None = None
    workflow_current_step_id: str | None = None


@dataclass
class AutonomyPolicyState:
    updated_at: str | None = None
    last_trigger_source: str | None = None
    last_started_at: str | None = None
    last_finished_at: str | None = None
    last_result_status: str = "idle"
    last_result_message: str = "No runs recorded yet."
    last_success_at: str | None = None
    last_failure_at: str | None = None
    last_blocked_at: str | None = None
    last_deferred_at: str | None = None
    last_deferred_reason: str | None = None
    consecutive_failures: int = 0
    cooldown_until: str | None = None
    cooldown_reason: str | None = None
    scheduler_min_interval_until: str | None = None
    maintenance_window_open: bool | None = None
    maintenance_window_label: str | None = None
    maintenance_window_next_open_at: str | None = None


class AutonomyRunController:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        research_self_evolution_module: ResearchSelfEvolutionModule | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "autonomy_run_status.json"
        self.policy_path = self.state_dir / "autonomy_policy_state.json"
        self.history_path = self.state_dir / "autonomy_run_history.jsonl"
        self.preflight = RuntimePreflightManager(state_dir=self.state_dir)
        self.workflow_engine = AutonomyWorkflowEngine(state_dir=self.state_dir)
        self.autonomy_outcome_runner = AutonomyOutcomeGradeRunner(
            state_dir=self.state_dir,
            outputs_dir=settings.outputs_dir,
        )
        self.research_self_evolution_module = research_self_evolution_module or ResearchSelfEvolutionModule(
            settings=settings,
            state_dir=self.state_dir,
            outputs_dir=settings.outputs_dir,
            external_brain_dir=settings.external_brain_dir,
        )
        self._task: asyncio.Task | None = None
        self._heartbeat_task: asyncio.Task | None = None
        self._status = self._read_existing()
        self._policy = self._read_existing_policy()
        self.recover_if_needed()

    def snapshot(self) -> dict:
        payload = asdict(self._status)
        payload["ops_policy"] = asdict(self._policy)
        return payload

    def policy_snapshot(self) -> dict:
        return asdict(self._policy)

    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def trigger(
        self,
        *,
        goals: list[str] | None = None,
        allow_promotion: bool = True,
        trigger_source: str = "manual",
    ) -> dict:
        if self.is_running():
            return self.snapshot()

        goals = [goal.strip() for goal in (goals or DEFAULT_AUTONOMY_GOALS) if str(goal).strip()]
        if not goals:
            goals = list(DEFAULT_AUTONOMY_GOALS)

        if trigger_source == "scheduler":
            policy_gate = self.evaluate_scheduler_policy()
            if not policy_gate["allowed"]:
                self._record_defer(policy_gate["reason"], policy_gate["message"])
                snapshot = self.snapshot()
                snapshot.update(
                    {
                        "status": "deferred",
                        "message": policy_gate["message"],
                        "deferred": True,
                        "defer_reason": policy_gate["reason"],
                        "next_eligible_at": policy_gate["next_eligible_at"],
                    }
                )
                return snapshot

        trace_id = generate_trace_id("autonomy")
        with trace_scope(
            trace_id=trace_id,
            flow_id="autonomy",
            trace_kind="autonomy_run",
            metadata={
                "goals": goals,
                "allow_promotion": allow_promotion,
                "trigger_source": trigger_source,
            },
        ):
            preflight = await asyncio.to_thread(self.preflight.run)
            emit_event(
                "progress",
                {
                    "step": "RUNTIME_PREFLIGHT",
                    "message": f"Runtime preflight status: {preflight['overall_status']}.",
                    "runtime_preflight_path": preflight["path"],
                },
            )
            if preflight["overall_status"] == "blocked":
                effective_preflight_status = self._effective_preflight_status(preflight)
                blocked_at = self._utc_now()
                blocked_run_id = blocked_at.strftime("%Y%m%dT%H%M%SZ")
                self._status = AutonomyRunStatus(
                    status="blocked",
                    run_id=blocked_run_id,
                    goals=goals,
                    allow_promotion=allow_promotion,
                    started_at=blocked_at.isoformat(),
                    finished_at=blocked_at.isoformat(),
                    message=f"Autonomy cycle {blocked_run_id} blocked by runtime preflight.",
                    attempt_count=self._status.attempt_count + 1,
                    preflight_status=effective_preflight_status,
                    preflight_status_path=preflight["path"],
                    trigger_source=trigger_source,
                    trace_id=trace_id,
                )
                self._record_result(
                    "blocked",
                    self._status.message,
                    trigger_source=trigger_source,
                )
                self._record_lifecycle()
                self._write()
                self._append_history_and_refresh_outcome_grade()
                emit_event(
                    "progress",
                    {
                        "step": "STOP",
                        "message": self._status.message,
                        "autonomy_run_status_path": str(self.path),
                    },
                )
                return self.snapshot()

            run_started_at = self._utc_now()
            run_id = run_started_at.strftime("%Y%m%dT%H%M%SZ")
            effective_preflight_status = self._effective_preflight_status(preflight)
            self._status = AutonomyRunStatus(
                status="running",
                run_id=run_id,
                goals=goals,
                allow_promotion=allow_promotion,
                started_at=run_started_at.isoformat(),
                message=f"Autonomy cycle {run_id} is running.",
                attempt_count=self._status.attempt_count + 1,
                preflight_status=effective_preflight_status,
                preflight_status_path=preflight["path"],
                trigger_source=trigger_source,
                trace_id=trace_id,
            )
            workflow = self._create_run_workflow(
                run_id=run_id,
                goals=goals,
                trace_id=trace_id,
                trigger_source=trigger_source,
            )
            self._status.workflow_id = workflow.workflow_id
            self._status.workflow_status = workflow.status
            self._status.workflow_current_step_id = workflow.current_step_id
            self._record_run_start(trigger_source=trigger_source, started_at=run_started_at)
            self._write()
            emit_event(
                "progress",
                {
                    "step": "AUTONOMOUS",
                    "message": f"Starting autonomy cycle {run_id} with goals: {', '.join(goals)}.",
                    "autonomy_run_status_path": str(self.path),
                },
            )
            self._task = asyncio.create_task(self._run_cycle(goals, allow_promotion, trigger_source))
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
            return self.snapshot()

    def evaluate_scheduler_policy(self) -> dict[str, str | bool | None]:
        now = self._utc_now()
        maintenance = self._maintenance_window_state(now)
        cooldown_until = self._future_time(self._policy.cooldown_until, now)
        min_interval_until = self._future_time(self._policy.scheduler_min_interval_until, now)

        self._policy.updated_at = now.isoformat()
        self._policy.maintenance_window_open = bool(maintenance["open"])
        self._policy.maintenance_window_label = str(maintenance["label"])
        self._policy.maintenance_window_next_open_at = maintenance["next_open_at"]
        self._policy.cooldown_until = cooldown_until
        if cooldown_until is None:
            self._policy.cooldown_reason = None
        self._policy.scheduler_min_interval_until = min_interval_until
        self._write_policy()

        next_candidates = [
            raw
            for raw in (
                maintenance["next_open_at"] if not maintenance["open"] else None,
                cooldown_until,
                min_interval_until,
            )
            if raw
        ]
        next_eligible_at = max(next_candidates) if next_candidates else None
        if not maintenance["open"]:
            return {
                "allowed": False,
                "reason": "outside_maintenance_window",
                "message": f"Scheduler deferred autonomy run. Current local time is outside maintenance window {maintenance['label']}.",
                "next_eligible_at": next_eligible_at,
                "maintenance_window_open": maintenance["open"],
                "maintenance_window_label": maintenance["label"],
                "cooldown_until": cooldown_until,
            }
        if cooldown_until:
            reason = self._policy.cooldown_reason or "cooldown_active"
            return {
                "allowed": False,
                "reason": reason,
                "message": f"Scheduler deferred autonomy run. Cooldown active until {cooldown_until}.",
                "next_eligible_at": next_eligible_at,
                "maintenance_window_open": maintenance["open"],
                "maintenance_window_label": maintenance["label"],
                "cooldown_until": cooldown_until,
            }
        if min_interval_until:
            return {
                "allowed": False,
                "reason": "min_trigger_interval_guard",
                "message": f"Scheduler deferred autonomy run. Minimum trigger interval active until {min_interval_until}.",
                "next_eligible_at": next_eligible_at,
                "maintenance_window_open": maintenance["open"],
                "maintenance_window_label": maintenance["label"],
                "cooldown_until": cooldown_until,
            }
        return {
            "allowed": True,
            "reason": None,
            "message": "Scheduler policy allows an unattended autonomy cycle.",
            "next_eligible_at": None,
            "maintenance_window_open": maintenance["open"],
            "maintenance_window_label": maintenance["label"],
            "cooldown_until": cooldown_until,
        }

    def recover_if_needed(self) -> str | None:
        if self.is_running():
            return None
        if self._status.status == "running" and self._running_status_is_stale():
            return self.mark_stale("controller_restart_detected")
        return None

    def _running_status_is_stale(self) -> bool:
        heartbeat_or_start = self._parse_datetime(self._status.last_heartbeat_at) or self._parse_datetime(
            self._status.started_at
        )
        if heartbeat_or_start is None:
            return True
        stale_after = timedelta(minutes=max(1, self.settings.autonomy_stuck_minutes))
        return self._utc_now() - heartbeat_or_start > stale_after

    def mark_stale(self, reason: str) -> str | None:
        if self._status.status != "running":
            return None
        self._status.status = "interrupted"
        self._status.finished_at = self._utc_now().isoformat()
        self._status.message = f"Autonomy cycle {self._status.run_id} was interrupted: {reason}."
        self._status.recovery_action = reason
        self._status.error = None
        self._record_result(
            "interrupted",
            self._status.message,
            trigger_source=self._status.trigger_source or self._policy.last_trigger_source,
        )
        self._record_lifecycle()
        self._write()
        self._append_history_and_refresh_outcome_grade()
        with trace_scope(
            trace_id=self._status.trace_id or generate_trace_id("autonomy"),
            flow_id="autonomy",
            trace_kind="autonomy_run",
            metadata={"trigger_source": self._status.trigger_source or self._policy.last_trigger_source},
        ):
            emit_event(
                "progress",
                {
                    "step": "WATCHDOG_ALERT",
                    "message": self._status.message,
                    "autonomy_run_status_path": str(self.path),
                },
            )
        return reason

    async def _heartbeat_loop(self) -> None:
        try:
            while self.is_running():
                self._status.last_heartbeat_at = self._utc_now().isoformat()
                self._write()
                await asyncio.sleep(5)
        except asyncio.CancelledError:
            return

    async def _run_cycle(self, goals: list[str], allow_promotion: bool, trigger_source: str) -> None:
        try:
            result = await self.research_self_evolution_module.run_autonomy_cycle(
                goals,
                allow_promotion=allow_promotion,
                step_callback=self._workflow_step_callback,
            )
        except Exception as exc:
            self._mark_current_workflow_failed(str(exc))
            self._status.status = "failed"
            self._status.finished_at = self._utc_now().isoformat()
            self._status.message = f"Autonomy cycle {self._status.run_id} failed."
            self._status.error = str(exc)
            self._record_result(
                "failed",
                self._status.message,
                trigger_source=trigger_source,
            )
            self._record_lifecycle()
            self._stop_heartbeat()
            self._write()
            self._append_history_and_refresh_outcome_grade()
            emit_event(
                "error",
                {
                    "step": "AUTONOMOUS",
                    "message": f"Autonomy cycle {self._status.run_id} failed: {exc}",
                    "autonomy_run_status_path": str(self.path),
                },
            )
            return

        self._status.status = "completed"
        self._status.finished_at = self._utc_now().isoformat()
        self._status.final_mode = result.final_mode
        self._status.autonomy_state_path = result.autonomy_state_path
        self._status.self_upgrade_report_path = result.self_upgrade_report_path
        self._status.research_pulse_report_path = result.research_pulse_report_path
        self._status.message = f"Autonomy cycle {self._status.run_id} completed in mode {result.final_mode}."
        self._status.error = None
        self._status.recovery_action = None
        self._refresh_workflow_status_from_engine()
        self._record_result(
            "completed",
            self._status.message,
            trigger_source=trigger_source,
        )
        self._record_lifecycle(result)
        self._stop_heartbeat()
        self._write()
        self._append_history_and_refresh_outcome_grade()
        emit_event(
            "progress",
            {
                "step": "DONE",
                "message": self._status.message,
                "autonomy_state_path": result.autonomy_state_path,
                "autonomy_run_status_path": str(self.path),
            },
        )

    def _record_run_start(self, *, trigger_source: str, started_at: datetime) -> None:
        self._policy.updated_at = started_at.isoformat()
        self._policy.last_trigger_source = trigger_source
        self._policy.last_started_at = started_at.isoformat()
        self._policy.scheduler_min_interval_until = (
            started_at + timedelta(minutes=max(1, self.settings.autonomy_min_trigger_interval_minutes))
        ).isoformat()
        self._write_policy()

    def _record_defer(self, reason: str | None, message: str) -> None:
        now = self._utc_now()
        self._policy.updated_at = now.isoformat()
        self._policy.last_deferred_at = now.isoformat()
        self._policy.last_deferred_reason = reason
        self._policy.last_result_message = message
        self._write_policy()

    def _record_result(self, status: str, message: str, *, trigger_source: str | None) -> None:
        now = self._utc_now()
        self._policy.updated_at = now.isoformat()
        self._policy.last_trigger_source = trigger_source or self._policy.last_trigger_source
        self._policy.last_finished_at = now.isoformat()
        self._policy.last_result_status = status
        self._policy.last_result_message = message

        if status == "completed":
            self._policy.last_success_at = now.isoformat()
            self._policy.consecutive_failures = 0
            self._policy.cooldown_until = None
            self._policy.cooldown_reason = None
        elif status == "blocked":
            self._policy.last_blocked_at = now.isoformat()
            self._set_cooldown(
                minutes=max(1, self.settings.autonomy_blocked_backoff_minutes),
                reason="preflight_blocked",
                now=now,
            )
        elif status in {"failed", "interrupted"}:
            self._policy.last_failure_at = now.isoformat()
            self._policy.consecutive_failures = max(0, self._policy.consecutive_failures) + 1
            base_minutes = (
                self.settings.autonomy_failed_backoff_minutes
                if status == "failed"
                else self.settings.autonomy_interrupted_backoff_minutes
            )
            self._set_cooldown(
                minutes=max(1, base_minutes) * max(1, self._policy.consecutive_failures),
                reason=f"{status}_backoff",
                now=now,
            )

        self._write_policy()

    def _set_cooldown(self, *, minutes: int, reason: str, now: datetime) -> None:
        self._policy.cooldown_until = (now + timedelta(minutes=max(1, minutes))).isoformat()
        self._policy.cooldown_reason = reason

    def _maintenance_window_state(self, now: datetime) -> dict[str, str | bool | None]:
        start_hour = max(0, min(23, self.settings.autonomy_maintenance_start_hour_local))
        end_hour = max(0, min(23, self.settings.autonomy_maintenance_end_hour_local))
        label = f"{start_hour:02d}:00-{end_hour:02d}:00 {self.settings.runtime_timezone}"
        if not self.settings.autonomy_maintenance_window_enabled:
            return {"open": True, "label": f"disabled ({label})", "next_open_at": None}

        zone = self._runtime_zone()
        local_now = now.astimezone(zone)
        hour = local_now.hour
        if start_hour == end_hour:
            return {"open": True, "label": f"all-day ({label})", "next_open_at": None}
        if start_hour < end_hour:
            is_open = start_hour <= hour < end_hour
        else:
            is_open = hour >= start_hour or hour < end_hour

        if is_open:
            return {"open": True, "label": label, "next_open_at": None}

        candidate = local_now.replace(hour=start_hour, minute=0, second=0, microsecond=0)
        if local_now >= candidate:
            candidate += timedelta(days=1)
        return {
            "open": False,
            "label": label,
            "next_open_at": candidate.astimezone(timezone.utc).isoformat(),
        }

    def _runtime_zone(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.settings.runtime_timezone)
        except ZoneInfoNotFoundError:
            return timezone.utc

    def _future_time(self, raw: str | None, now: datetime) -> str | None:
        if not raw:
            return None
        parsed = self._parse_datetime(raw)
        if parsed is None or parsed <= now:
            return None
        return parsed.isoformat()

    def _parse_datetime(self, raw: str | None) -> datetime | None:
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None

    def _utc_now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _effective_preflight_status(self, preflight: dict) -> str:
        return str(preflight.get("operational_status") or preflight.get("overall_status") or "unknown")

    def _stop_heartbeat(self) -> None:
        if self._heartbeat_task is not None and not self._heartbeat_task.done():
            self._heartbeat_task.cancel()
        self._heartbeat_task = None

    def _read_existing(self) -> AutonomyRunStatus:
        if not self.path.exists():
            return AutonomyRunStatus()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AutonomyRunStatus()
        return AutonomyRunStatus(
            status=str(payload.get("status") or "idle"),
            run_id=payload.get("run_id"),
            trace_id=payload.get("trace_id"),
            goals=[str(item) for item in payload.get("goals", []) if str(item).strip()],
            allow_promotion=bool(payload.get("allow_promotion", True)),
            started_at=payload.get("started_at"),
            finished_at=payload.get("finished_at"),
            final_mode=payload.get("final_mode"),
            autonomy_state_path=payload.get("autonomy_state_path"),
            self_upgrade_report_path=payload.get("self_upgrade_report_path"),
            research_pulse_report_path=payload.get("research_pulse_report_path"),
            message=str(payload.get("message") or "Idle"),
            error=payload.get("error"),
            attempt_count=int(payload.get("attempt_count") or 0),
            last_heartbeat_at=payload.get("last_heartbeat_at"),
            preflight_status=payload.get("preflight_status"),
            preflight_status_path=payload.get("preflight_status_path"),
            recovery_action=payload.get("recovery_action"),
            trigger_source=payload.get("trigger_source"),
            lifecycle_stage=str(payload.get("lifecycle_stage") or "idle"),
            verification_status=payload.get("verification_status"),
            failure_category=payload.get("failure_category"),
            lifecycle_record_path=payload.get("lifecycle_record_path"),
            workflow_id=payload.get("workflow_id"),
            workflow_status=payload.get("workflow_status"),
            workflow_current_step_id=payload.get("workflow_current_step_id"),
        )

    def _read_existing_policy(self) -> AutonomyPolicyState:
        if not self.policy_path.exists():
            return AutonomyPolicyState()
        try:
            payload = json.loads(self.policy_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return AutonomyPolicyState()
        return AutonomyPolicyState(
            updated_at=payload.get("updated_at"),
            last_trigger_source=payload.get("last_trigger_source"),
            last_started_at=payload.get("last_started_at"),
            last_finished_at=payload.get("last_finished_at"),
            last_result_status=str(payload.get("last_result_status") or "idle"),
            last_result_message=str(payload.get("last_result_message") or "No runs recorded yet."),
            last_success_at=payload.get("last_success_at"),
            last_failure_at=payload.get("last_failure_at"),
            last_blocked_at=payload.get("last_blocked_at"),
            last_deferred_at=payload.get("last_deferred_at"),
            last_deferred_reason=payload.get("last_deferred_reason"),
            consecutive_failures=int(payload.get("consecutive_failures") or 0),
            cooldown_until=payload.get("cooldown_until"),
            cooldown_reason=payload.get("cooldown_reason"),
            scheduler_min_interval_until=payload.get("scheduler_min_interval_until"),
            maintenance_window_open=payload.get("maintenance_window_open"),
            maintenance_window_label=payload.get("maintenance_window_label"),
            maintenance_window_next_open_at=payload.get("maintenance_window_next_open_at"),
        )

    def _write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(self._status), ensure_ascii=False, indent=2), encoding="utf-8")

    def _write_policy(self) -> None:
        self.policy_path.parent.mkdir(parents=True, exist_ok=True)
        self.policy_path.write_text(json.dumps(asdict(self._policy), ensure_ascii=False, indent=2), encoding="utf-8")

    def _record_lifecycle(self, result=None) -> None:
        record = build_autonomy_lifecycle_record(asdict(self._status), result)
        self._status.lifecycle_stage = record.lifecycle_stage
        self._status.verification_status = record.verification_status
        self._status.failure_category = record.failure_category
        self._status.lifecycle_record_path = write_autonomy_lifecycle_record(record, state_dir=self.state_dir)

    def _create_run_workflow(
        self,
        *,
        run_id: str,
        goals: list[str],
        trace_id: str,
        trigger_source: str,
    ):
        goal_label = ", ".join(goal for goal in goals if goal.strip()) or "autonomy maintenance"
        steps: list[dict[str, object]] = []
        previous_step_id: str | None = None
        for step_id, title in AUTONOMY_WORKFLOW_STEP_DEFINITIONS:
            step_payload: dict[str, object] = {
                "step_id": step_id,
                "goal": title,
                "owner_agent": "autonomy_controller",
                "risk_class": "local_write",
                "allowed_paths": ["runtime/state", "runtime/outputs"],
                "rollback_tier": "state_only",
            }
            if previous_step_id:
                step_payload["depends_on"] = [previous_step_id]
            steps.append(step_payload)
            previous_step_id = step_id
        return self.workflow_engine.create_workflow(
            workflow_id=f"autonomy-{run_id}",
            goal=f"Autonomy cycle for {goal_label} ({trigger_source})",
            owner_agent="autonomy_controller",
            run_id=run_id,
            trace_id=trace_id,
            steps=steps,
        )

    def _workflow_step_callback(self, event: str, step_id: str, payload: dict | None = None) -> None:
        workflow_id = self._status.workflow_id
        if not workflow_id:
            return
        payload = payload or {}
        if event == "start":
            record = self.workflow_engine.start_step(
                workflow_id,
                step_id=step_id,
                detail=str(payload.get("detail") or ""),
            )
            record = self.workflow_engine.transition_step(
                workflow_id,
                step_id,
                status="executing",
                detail=str(payload.get("detail") or ""),
            )
        elif event == "complete":
            checks = self._workflow_verification_checks(payload)
            record = self.workflow_engine.complete_step(
                workflow_id,
                step_id,
                verification_checks=checks,
                output_artifacts={
                    str(key): str(value)
                    for key, value in (payload.get("output_artifacts") or {}).items()
                    if value
                },
            )
        elif event == "fail":
            record = self.workflow_engine.fail_step(
                workflow_id,
                step_id,
                message=str(payload.get("message") or payload.get("detail") or f"Workflow step failed: {step_id}"),
                error=payload.get("error"),
            )
        else:
            return
        self._status.workflow_status = record.status
        self._status.workflow_current_step_id = record.current_step_id
        self._write()

    def _workflow_verification_checks(self, payload: dict) -> list[VerificationCheck]:
        checks: list[VerificationCheck] = []
        for item in payload.get("verification_checks", []):
            if not isinstance(item, dict):
                continue
            checks.append(
                VerificationCheck(
                    name=str(item.get("name") or "step_check"),
                    status=str(item.get("status") or PASS),
                    detail=str(item.get("detail") or ""),
                    path=item.get("path"),
                )
            )
        if checks:
            return checks

        output_artifacts = {
            str(key): str(value)
            for key, value in (payload.get("output_artifacts") or {}).items()
            if value
        }
        for name, raw_path in output_artifacts.items():
            path = Path(raw_path)
            checks.append(
                VerificationCheck(
                    name=name,
                    status=PASS if path.exists() else FAIL,
                    detail=f"{name} exists." if path.exists() else f"{name} is missing.",
                    path=str(path),
                )
            )
        if checks:
            return checks
        return [
            VerificationCheck(
                name="step_completed",
                status=PASS,
                detail=str(payload.get("detail") or "Workflow step completed."),
            )
        ]

    def _refresh_workflow_status_from_engine(self) -> None:
        workflow_id = self._status.workflow_id
        if not workflow_id:
            return
        record = self.workflow_engine.get_workflow(workflow_id)
        if record is None:
            return
        self._status.workflow_status = record.status
        self._status.workflow_current_step_id = record.current_step_id

    def _mark_current_workflow_failed(self, message: str) -> None:
        workflow_id = self._status.workflow_id
        step_id = self._status.workflow_current_step_id
        if not workflow_id or not step_id:
            return
        try:
            record = self.workflow_engine.fail_step(
                workflow_id,
                step_id,
                message=message,
                error=message,
            )
        except (KeyError, ValueError):
            return
        self._status.workflow_status = record.status
        self._status.workflow_current_step_id = record.current_step_id

    def _append_history_and_refresh_outcome_grade(self) -> None:
        entry = asdict(self._status)
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        with contextlib.suppress(Exception):
            self.autonomy_outcome_runner.run()
