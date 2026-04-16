from __future__ import annotations

import asyncio
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.evals import SoakCampaignRunner, SoakProveOutRunner
from ecosystem.observability.events import emit_event
from ecosystem.runtime.autonomy_lifecycle import read_latest_lifecycle_status
from ecosystem.runtime.ops_reporter import RuntimeOpsReporter
from ecosystem.runtime.preflight import RuntimePreflightManager


@dataclass
class RuntimeWatchdogStatus:
    updated_at: str
    status: str
    message: str
    preflight_status: str
    scheduler_running: bool
    scheduler_idle_seconds: float
    autonomy_status: str
    autonomy_run_id: str | None
    autonomy_last_heartbeat_at: str | None
    autonomy_lifecycle_status: str
    research_queue_depth: int
    queue_warn_threshold: int
    queue_saturation: bool
    stale_source_count: int
    stale_sources: list[str]
    soak_proveout_status: str
    soak_proveout_reason: str | None
    maintenance_window_open: bool | None
    maintenance_window_label: str | None
    cooldown_until: str | None
    daily_report_path: str | None
    weekly_audit_path: str | None
    daily_overdue: bool = False
    weekly_overdue: bool = False
    recovery_action: str | None = None
    soak_maintenance_running: bool = False
    soak_maintenance_due: bool = False
    soak_maintenance_interval_minutes: int | None = None
    soak_maintenance_next_due_at: str | None = None
    last_soak_campaign_at: str | None = None


class RuntimeWatchdog:
    def __init__(
        self,
        *,
        scheduler,
        autonomy_controller,
        preflight_manager: RuntimePreflightManager | None = None,
        state_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.scheduler = scheduler
        self.autonomy_controller = autonomy_controller
        self.preflight_manager = preflight_manager or RuntimePreflightManager(state_dir=state_dir)
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "runtime_watchdog_status.json"
        self.ops_reporter = RuntimeOpsReporter(state_dir=self.state_dir)
        self.soak_campaign_runner = SoakCampaignRunner(state_dir=self.state_dir)
        self.soak_proveout_runner = SoakProveOutRunner(state_dir=self.state_dir)
        self._current_status = self._read_existing().get("status")
        self._task: asyncio.Task | None = None
        self._soak_maintenance_task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            await self._task
            return
        self._task = asyncio.current_task()
        while True:
            snapshot = await asyncio.to_thread(self.tick)
            if self._should_schedule_soak_maintenance(snapshot):
                self._soak_maintenance_task = asyncio.create_task(self._run_soak_maintenance())
            await asyncio.sleep(max(10, self.settings.watchdog_interval_seconds))

    def tick(self) -> dict[str, Any]:
        preflight = self.preflight_manager.run()
        preflight_status = str(preflight.get("operational_status") or preflight.get("overall_status") or "unknown")
        recovery_action = self.autonomy_controller.recover_if_needed()
        snapshot = self.autonomy_controller.snapshot()
        policy_snapshot = getattr(self.autonomy_controller, "policy_snapshot", None)
        policy = policy_snapshot() if callable(policy_snapshot) else {}
        lifecycle_status = read_latest_lifecycle_status(self.state_dir)
        ops_reports = self.ops_reporter.tick()
        research_queue = self._read_json(self.state_dir / "external_research_queue.json", {"items": []})
        source_health = self._read_json(self.state_dir / "source_health.json", {"items": []})
        soak_proveout = self._read_json(
            self.state_dir / "latest_soak_proveout.json",
            {"overall_status": "unknown", "reason": "Soak prove-out has not been evaluated yet."},
        )
        latest_campaign = self._read_json(self.state_dir / "latest_soak_campaign.json", {})
        campaign_history = self._read_soak_campaign_history()
        queue_depth = len(research_queue.get("items", [])) if isinstance(research_queue, dict) else 0
        queue_warn_threshold = max(1, int(self.settings.watchdog_research_queue_warn_size))
        queue_saturation = queue_depth >= queue_warn_threshold
        stale_sources = self._find_stale_sources(source_health.get("items", []))
        soak_maintenance_interval_minutes = self._soak_maintenance_interval_minutes()
        soak_maintenance_next_due_at = self._next_soak_maintenance_due_at(
            latest_campaign=latest_campaign,
            proveout=soak_proveout,
            campaign_history=campaign_history,
        )
        soak_maintenance_due = self._is_soak_maintenance_due(
            preflight_status=preflight_status,
            proveout_status=str(soak_proveout.get("overall_status") or "unknown"),
            next_due_at=soak_maintenance_next_due_at,
        )

        issues: list[str] = []
        blocked_message: str | None = None
        if preflight_status == "blocked":
            blocked_message = "Runtime preflight is blocked."
        elif preflight_status == "degraded":
            issues.append("Runtime preflight is degraded.")

        if snapshot.get("status") == "running":
            heartbeat_age = self._heartbeat_age_seconds(snapshot.get("last_heartbeat_at"))
            if heartbeat_age is not None and heartbeat_age > self.settings.autonomy_stuck_minutes * 60:
                stale_action = self.autonomy_controller.mark_stale("heartbeat_timeout")
                recovery_action = recovery_action or stale_action
                snapshot = self.autonomy_controller.snapshot()
                blocked_message = f"Autonomy run {snapshot.get('run_id') or 'unknown'} was marked stale."

        if queue_saturation:
            issues.append(f"Research queue depth {queue_depth} reached the warning threshold {queue_warn_threshold}.")

        if stale_sources:
            issues.append(f"{len(stale_sources)} knowledge source(s) are stale: {', '.join(stale_sources[:4])}.")

        soak_proveout_status = str(soak_proveout.get("overall_status") or "unknown")
        soak_proveout_reason = str(soak_proveout.get("reason") or "") or None
        if soak_proveout_status in {"degraded", "blocked"}:
            issues.append(f"Soak prove-out is {soak_proveout_status}: {soak_proveout_reason}")

        if lifecycle_status in {"fail", "unknown"}:
            issues.append(f"Latest autonomy lifecycle verification is {lifecycle_status}.")

        if bool(ops_reports.get("daily_overdue")):
            issues.append("Daily runtime summary is overdue.")

        if bool(ops_reports.get("weekly_overdue")):
            issues.append("Weekly runtime audit is overdue.")

        if blocked_message:
            status = "blocked"
            message = blocked_message
        elif issues:
            status = "degraded"
            message = " ".join(issues)
        else:
            status = "healthy"
            message = "Runtime watchdog healthy."

        payload = asdict(
            RuntimeWatchdogStatus(
                updated_at=datetime.now(timezone.utc).isoformat(),
                status=status,
                message=message,
                preflight_status=preflight_status,
                scheduler_running=bool(getattr(self.scheduler, "is_running", False)),
                scheduler_idle_seconds=round(float(self.scheduler.idle_seconds()), 3),
                autonomy_status=str(snapshot.get("status") or "idle"),
                autonomy_run_id=snapshot.get("run_id"),
                autonomy_last_heartbeat_at=snapshot.get("last_heartbeat_at"),
                autonomy_lifecycle_status=lifecycle_status,
                research_queue_depth=queue_depth,
                queue_warn_threshold=queue_warn_threshold,
                queue_saturation=queue_saturation,
                stale_source_count=len(stale_sources),
                stale_sources=stale_sources,
                soak_proveout_status=soak_proveout_status,
                soak_proveout_reason=soak_proveout_reason,
                maintenance_window_open=policy.get("maintenance_window_open"),
                maintenance_window_label=policy.get("maintenance_window_label"),
                cooldown_until=policy.get("cooldown_until"),
                daily_report_path=ops_reports.get("latest_daily_report_path"),
                weekly_audit_path=ops_reports.get("latest_weekly_audit_path"),
                daily_overdue=bool(ops_reports.get("daily_overdue", False)),
                weekly_overdue=bool(ops_reports.get("weekly_overdue", False)),
                recovery_action=recovery_action,
                soak_maintenance_running=self._soak_maintenance_task is not None
                and not self._soak_maintenance_task.done(),
                soak_maintenance_due=soak_maintenance_due,
                soak_maintenance_interval_minutes=soak_maintenance_interval_minutes,
                soak_maintenance_next_due_at=soak_maintenance_next_due_at,
                last_soak_campaign_at=latest_campaign.get("updated_at"),
            )
        )
        self._write(payload)
        if status in {"blocked", "degraded"} and status != self._current_status:
            emit_event(
                "progress",
                {
                    "step": "WATCHDOG_ALERT",
                    "message": message,
                    "runtime_watchdog_status_path": str(self.path),
                    "runtime_preflight_path": preflight.get("path"),
                },
        )
        self._current_status = status
        refreshed_ops_reports = self.ops_reporter.tick()
        payload["daily_report_path"] = refreshed_ops_reports.get("latest_daily_report_path")
        payload["weekly_audit_path"] = refreshed_ops_reports.get("latest_weekly_audit_path")
        payload["daily_overdue"] = bool(refreshed_ops_reports.get("daily_overdue", False))
        payload["weekly_overdue"] = bool(refreshed_ops_reports.get("weekly_overdue", False))
        self._write(payload)
        return payload

    async def _run_soak_maintenance(self) -> None:
        try:
            emit_event(
                "progress",
                {
                    "step": "EVALUATION",
                    "message": "Watchdog is starting a maintenance soak campaign to build prove-out history.",
                    "runtime_watchdog_status_path": str(self.path),
                },
            )
            campaign = await asyncio.to_thread(
                self.soak_campaign_runner.run,
                rounds=1,
                interval_minutes=0,
                probe_count=self.settings.soak_campaign_probe_count,
                sleep_between_rounds=False,
            )
            proveout = await asyncio.to_thread(self.soak_proveout_runner.run)
            emit_event(
                "progress",
                {
                    "step": "EVALUATION",
                    "message": "Maintenance soak campaign completed.",
                    "soak_campaign_report_path": campaign.get("report_path"),
                    "soak_proveout_status": proveout.get("overall_status"),
                },
            )
        except Exception as exc:
            emit_event(
                "error",
                {
                    "step": "EVALUATION",
                    "message": f"Maintenance soak campaign failed: {exc}",
                    "runtime_watchdog_status_path": str(self.path),
                },
            )
        finally:
            self._soak_maintenance_task = None

    def snapshot(self) -> dict[str, Any]:
        return self._read_existing()

    def _write(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _read_existing(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "status": "unknown",
                "message": "Watchdog has not run yet.",
            }
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {
                "updated_at": None,
                "status": "unknown",
                "message": "Failed to read watchdog state.",
            }

    def _heartbeat_age_seconds(self, raw: str | None) -> float | None:
        if not raw:
            return None
        try:
            started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
        return max(0.0, (datetime.now(timezone.utc) - started).total_seconds())

    def _find_stale_sources(self, items: list[dict[str, Any]]) -> list[str]:
        stale_sources: list[str] = []
        stale_after_seconds = max(1, int(self.settings.watchdog_source_stale_hours)) * 3600
        now = datetime.now(timezone.utc)
        for item in items:
            status = str(item.get("status") or "")
            if status == "error":
                continue
            last_success_raw = item.get("last_success_at") or item.get("last_checked_at")
            if not last_success_raw:
                continue
            try:
                last_success = datetime.fromisoformat(str(last_success_raw).replace("Z", "+00:00"))
            except ValueError:
                continue
            if (now - last_success).total_seconds() > stale_after_seconds:
                stale_sources.append(str(item.get("source_id") or item.get("label") or "unknown"))
        return stale_sources

    def _should_schedule_soak_maintenance(self, snapshot: dict[str, Any]) -> bool:
        if self._soak_maintenance_task is not None and not self._soak_maintenance_task.done():
            return False
        if bool(snapshot.get("soak_maintenance_due")) is False:
            return False
        if not bool(getattr(self.scheduler, "is_running", False)):
            return False
        if float(snapshot.get("scheduler_idle_seconds") or 0.0) < self.settings.scheduler_idle_minutes * 60:
            return False
        return not self.autonomy_controller.is_running()

    def _soak_maintenance_interval_minutes(self) -> int:
        required_campaigns = max(1, int(self.settings.soak_proveout_required_campaigns))
        required_hours = max(0.0, float(self.settings.soak_proveout_required_hours))
        if required_campaigns <= 1:
            return max(15, int(math.ceil(required_hours * 60.0)) or 15)
        required_spacing = math.ceil((required_hours * 60.0) / max(1, required_campaigns - 1))
        return max(15, int(required_spacing))

    def _next_soak_maintenance_due_at(
        self,
        *,
        latest_campaign: dict[str, Any],
        proveout: dict[str, Any],
        campaign_history: list[dict[str, Any]],
    ) -> str | None:
        latest_at = self._parse_dt(latest_campaign.get("updated_at"))
        strategic_due_at = self._proveout_target_due_at(proveout=proveout, campaign_history=campaign_history)
        if latest_at is None:
            if strategic_due_at is not None:
                return max(self._utc_now(), strategic_due_at).isoformat()
            return self._utc_now().isoformat()
        next_due = latest_at + timedelta(minutes=self._soak_maintenance_interval_minutes())
        if strategic_due_at is not None:
            next_due = max(next_due, strategic_due_at)
        return next_due.isoformat()

    def _proveout_target_due_at(
        self,
        *,
        proveout: dict[str, Any],
        campaign_history: list[dict[str, Any]],
    ) -> datetime | None:
        required_campaigns = max(1, int(self.settings.soak_proveout_required_campaigns))
        required_hours = max(0.0, float(self.settings.soak_proveout_required_hours))
        proveout_status = str(proveout.get("overall_status") or "unknown")
        if proveout_status == "pass" or required_campaigns <= 1 or required_hours <= 0.0:
            return None
        if len(campaign_history) < required_campaigns:
            return None

        retained_history = campaign_history[-max(1, required_campaigns - 1) :]
        oldest_retained = retained_history[0] if retained_history else None
        oldest_started_at = self._parse_dt(
            (oldest_retained or {}).get("started_at") or (oldest_retained or {}).get("updated_at")
        )
        if oldest_started_at is None:
            return None
        return oldest_started_at + timedelta(hours=required_hours)

    def _is_soak_maintenance_due(
        self,
        *,
        preflight_status: str,
        proveout_status: str,
        next_due_at: str | None,
    ) -> bool:
        if preflight_status != "healthy":
            return False
        if proveout_status == "pass":
            return False
        due_at = self._parse_dt(next_due_at)
        if due_at is None:
            return True
        return due_at <= self._utc_now()

    def _parse_dt(self, raw: Any) -> datetime | None:
        if not raw:
            return None
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return None

    def _utc_now(self) -> datetime:
        return datetime.now(timezone.utc)

    def _read_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return default

    def _read_soak_campaign_history(self) -> list[dict[str, Any]]:
        path = self.state_dir / "soak_campaign_history.jsonl"
        if not path.exists():
            return []
        items: list[dict[str, Any]] = []
        try:
            raw_lines = path.read_text(encoding="utf-8-sig").splitlines()
        except OSError:
            return []
        for raw in raw_lines:
            line = raw.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                items.append(payload)
        items.sort(key=lambda item: str(item.get("updated_at") or ""))
        return items
