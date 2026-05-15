from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import LLMClient
from ecosystem.observability.events import emit_event
from ecosystem.runtime.autonomy_control import AutonomyRunController, DEFAULT_AUTONOMY_GOALS


class EvolutionScheduler:
    """Idle-time autonomy scheduler with persisted heartbeat status."""

    def __init__(
        self,
        client: LLMClient,
        *,
        controller: AutonomyRunController | None = None,
        state_dir: Path | None = None,
    ) -> None:
        self.client = client
        self.settings = get_settings()
        self.controller = controller or AutonomyRunController(state_dir=state_dir)
        self.state_dir = state_dir or self.settings.state_dir
        self.path = self.state_dir / "scheduler_status.json"
        self.last_activity = datetime.now(timezone.utc)
        self.idle_threshold = timedelta(minutes=self.settings.scheduler_idle_minutes)
        self.poll_interval_seconds = max(15, min(60, self.settings.watchdog_interval_seconds))
        self._task: asyncio.Task | None = None
        self._last_triggered_at: str | None = None
        self._last_result: str = "Scheduler idle."
        self._last_skip_reason: str | None = None
        self._policy_snapshot: dict[str, str | bool | None] = {
            "allowed": True,
            "reason": None,
            "message": "Scheduler policy allows an unattended autonomy cycle.",
            "next_eligible_at": None,
            "maintenance_window_open": True,
            "maintenance_window_label": "not evaluated",
            "cooldown_until": None,
        }

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def idle_seconds(self) -> float:
        return max(0.0, (datetime.now(timezone.utc) - self.last_activity).total_seconds())

    def record_activity(self) -> None:
        self.last_activity = datetime.now(timezone.utc)
        self._last_result = "User activity detected. Idle timer reset."
        self._last_skip_reason = None
        self._write_status()

    async def start_heartbeat(self) -> None:
        if self.is_running:
            await self._task
            return
        self._task = asyncio.current_task()
        self._write_status()
        while True:
            if not self.settings.autonomy_enabled:
                self._last_result = "Autonomy is disabled in settings."
                self._last_skip_reason = "autonomy_disabled"
                self._write_status()
                await asyncio.sleep(self.poll_interval_seconds * 2)
                continue

            self._policy_snapshot = self.controller.evaluate_scheduler_policy()
            self._write_status()
            if self.idle_seconds() >= self.idle_threshold.total_seconds() and not self.controller.is_running():
                if bool(self._policy_snapshot.get("allowed")):
                    await self.trigger_evolution()
                else:
                    self._last_skip_reason = str(self._policy_snapshot.get("reason") or "scheduler_policy")
                    self._last_result = str(self._policy_snapshot.get("message") or "Scheduler deferred.")
                    self._write_status()
            await asyncio.sleep(self.poll_interval_seconds)

    async def trigger_evolution(self) -> dict:
        self._last_triggered_at = datetime.now(timezone.utc).isoformat()
        emit_event(
            "progress",
            {
                "step": "AUTONOMOUS",
                "message": "Idle threshold reached. Triggering unattended autonomy cycle.",
                "scheduler_status_path": str(self.path),
            },
        )
        snapshot = await self.controller.trigger(
            goals=DEFAULT_AUTONOMY_GOALS,
            allow_promotion=True,
            trigger_source="scheduler",
        )
        self._last_result = str(snapshot.get("message") or "Autonomy cycle requested.")
        self._last_skip_reason = None
        self.record_activity()
        self._write_status()
        return snapshot

    def _write_status(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        payload = {
            "updated_at": now,
            "last_tick_at": now,
            "last_activity_at": self.last_activity.isoformat(),
            "last_triggered_at": self._last_triggered_at,
            "idle_seconds": round(self.idle_seconds(), 3),
            "idle_threshold_seconds": int(self.idle_threshold.total_seconds()),
            "poll_interval_seconds": self.poll_interval_seconds,
            "scheduler_running": self.is_running,
            "autonomy_running": self.controller.is_running(),
            "message": self._last_result,
            "last_skip_reason": self._last_skip_reason,
            "maintenance_window_open": self._policy_snapshot.get("maintenance_window_open"),
            "maintenance_window_label": self._policy_snapshot.get("maintenance_window_label"),
            "cooldown_until": self._policy_snapshot.get("cooldown_until"),
            "next_eligible_at": self._policy_snapshot.get("next_eligible_at"),
            "min_trigger_interval_minutes": self.settings.autonomy_min_trigger_interval_minutes,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
