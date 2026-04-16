from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ecosystem.config import get_settings
from ecosystem.observability.events import read_recent_events


WEEKDAY_ORDER = {
    "MON": 0,
    "TUE": 1,
    "WED": 2,
    "THU": 3,
    "FRI": 4,
    "SAT": 5,
    "SUN": 6,
}


@dataclass
class RuntimeOpsReportState:
    updated_at: str | None = None
    timezone: str = "UTC"
    daily_summary_hour_local: int = 7
    weekly_audit_day_local: str = "SUN"
    weekly_audit_hour_local: int = 8
    latest_daily_report_path: str | None = None
    latest_daily_report_generated_at: str | None = None
    latest_daily_report_date_local: str | None = None
    latest_weekly_audit_path: str | None = None
    latest_weekly_audit_generated_at: str | None = None
    latest_weekly_audit_week_local: str | None = None
    next_daily_due_at: str | None = None
    next_weekly_due_at: str | None = None
    daily_overdue: bool = False
    weekly_overdue: bool = False


class RuntimeOpsReporter:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "runtime_ops_reports.json"

    def tick(self, *, force_daily: bool = False, force_weekly: bool = False) -> dict[str, Any]:
        state = self._read_existing()
        now_utc = datetime.now(timezone.utc)
        local_now = now_utc.astimezone(self._runtime_zone())
        snapshot: dict[str, Any] | None = None

        state.updated_at = now_utc.isoformat()
        state.timezone = self.settings.runtime_timezone
        state.daily_summary_hour_local = self.settings.autonomy_daily_summary_hour_local
        state.weekly_audit_day_local = self.settings.autonomy_weekly_audit_day_local.upper()
        state.weekly_audit_hour_local = self.settings.autonomy_weekly_audit_hour_local
        state.next_daily_due_at = self._next_daily_due(local_now).astimezone(timezone.utc).isoformat()
        state.next_weekly_due_at = self._next_weekly_due(local_now).astimezone(timezone.utc).isoformat()

        if force_daily or self._daily_due(state, local_now):
            snapshot = snapshot or self._build_runtime_snapshot(state)
            path = self._write_daily_report(snapshot, local_now)
            state.latest_daily_report_path = str(path)
            state.latest_daily_report_generated_at = now_utc.isoformat()
            state.latest_daily_report_date_local = local_now.date().isoformat()
        elif self._daily_refresh_due(state, local_now):
            snapshot = snapshot or self._build_runtime_snapshot(state)
            if self._daily_report_is_stale(state, snapshot, local_now):
                path = self._write_daily_report(snapshot, local_now)
                state.latest_daily_report_path = str(path)
                state.latest_daily_report_generated_at = now_utc.isoformat()
                state.latest_daily_report_date_local = local_now.date().isoformat()

        if force_weekly or self._weekly_due(state, local_now):
            snapshot = snapshot or self._build_runtime_snapshot(state)
            path = self._write_weekly_audit(snapshot, local_now)
            state.latest_weekly_audit_path = str(path)
            state.latest_weekly_audit_generated_at = now_utc.isoformat()
            state.latest_weekly_audit_week_local = self._week_token(local_now)

        state.daily_overdue = self._is_daily_overdue(state, local_now)
        state.weekly_overdue = self._is_weekly_overdue(state, local_now)
        self._write(state)
        return asdict(state)

    def snapshot(self) -> dict[str, Any]:
        return asdict(self._read_existing())

    def _daily_due(self, state: RuntimeOpsReportState, local_now: datetime) -> bool:
        due_today = local_now.replace(
            hour=self.settings.autonomy_daily_summary_hour_local,
            minute=0,
            second=0,
            microsecond=0,
        )
        if local_now < due_today:
            return False
        return state.latest_daily_report_date_local != local_now.date().isoformat()

    def _daily_refresh_due(self, state: RuntimeOpsReportState, local_now: datetime) -> bool:
        if state.latest_daily_report_date_local != local_now.date().isoformat():
            return False
        if not state.latest_daily_report_path:
            return False
        return Path(state.latest_daily_report_path).exists()

    def _daily_report_is_stale(
        self,
        state: RuntimeOpsReportState,
        snapshot: dict[str, Any],
        local_now: datetime,
    ) -> bool:
        if not state.latest_daily_report_path:
            return False
        try:
            content = Path(state.latest_daily_report_path).read_text(encoding="utf-8")
        except OSError:
            return False
        expected_lines = self._daily_status_lines(snapshot, local_now)
        return any(line not in content for line in expected_lines)

    def _weekly_due(self, state: RuntimeOpsReportState, local_now: datetime) -> bool:
        target_day = WEEKDAY_ORDER.get(self.settings.autonomy_weekly_audit_day_local.upper(), 6)
        if local_now.weekday() != target_day:
            return False
        due_today = local_now.replace(
            hour=self.settings.autonomy_weekly_audit_hour_local,
            minute=0,
            second=0,
            microsecond=0,
        )
        if local_now < due_today:
            return False
        return state.latest_weekly_audit_week_local != self._week_token(local_now)

    def _is_daily_overdue(self, state: RuntimeOpsReportState, local_now: datetime) -> bool:
        due_today = local_now.replace(
            hour=self.settings.autonomy_daily_summary_hour_local,
            minute=0,
            second=0,
            microsecond=0,
        )
        return local_now >= due_today and state.latest_daily_report_date_local != local_now.date().isoformat()

    def _is_weekly_overdue(self, state: RuntimeOpsReportState, local_now: datetime) -> bool:
        target_day = WEEKDAY_ORDER.get(self.settings.autonomy_weekly_audit_day_local.upper(), 6)
        if local_now.weekday() != target_day:
            return False
        due_today = local_now.replace(
            hour=self.settings.autonomy_weekly_audit_hour_local,
            minute=0,
            second=0,
            microsecond=0,
        )
        return local_now >= due_today and state.latest_weekly_audit_week_local != self._week_token(local_now)

    def _next_daily_due(self, local_now: datetime) -> datetime:
        due = local_now.replace(
            hour=self.settings.autonomy_daily_summary_hour_local,
            minute=0,
            second=0,
            microsecond=0,
        )
        if local_now >= due:
            due += timedelta(days=1)
        return due

    def _next_weekly_due(self, local_now: datetime) -> datetime:
        target_day = WEEKDAY_ORDER.get(self.settings.autonomy_weekly_audit_day_local.upper(), 6)
        due = local_now.replace(
            hour=self.settings.autonomy_weekly_audit_hour_local,
            minute=0,
            second=0,
            microsecond=0,
        )
        day_delta = (target_day - local_now.weekday()) % 7
        due += timedelta(days=day_delta)
        if local_now >= due:
            due += timedelta(days=7 if day_delta == 0 else 0)
        return due

    def _write_daily_report(self, snapshot: dict[str, Any], local_now: datetime) -> Path:
        path = self.outputs_dir / f"daily_runtime_summary_{local_now.strftime('%Y%m%d')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        content = [
            "# Daily Runtime Summary",
            "",
            f"- Generated at: `{datetime.now(timezone.utc).isoformat()}`",
            *self._daily_status_lines(snapshot, local_now),
            "",
            "## Open Bottlenecks",
            "",
        ]
        bottlenecks = snapshot.get("bottlenecks", [])
        if bottlenecks:
            content.extend(
                [
                    f"- `{item.get('severity', 'medium')}` {item.get('title')}: {item.get('detail')}"
                    for item in bottlenecks[:6]
                ]
            )
        else:
            content.append("- None")
        content.extend(
            [
                "",
                "## Latest Reports",
                "",
            ]
        )
        latest_paths = snapshot.get("autonomy", {}).get("latest_report_paths", {})
        rows = [f"- `{key}`: `{value}`" for key, value in latest_paths.items() if value]
        content.extend(rows or ["- None"])
        path.write_text("\n".join(content) + "\n", encoding="utf-8")
        return path

    def _daily_status_lines(self, snapshot: dict[str, Any], local_now: datetime) -> list[str]:
        return [
            f"- Local date: `{local_now.date().isoformat()}`",
            f"- Runtime mode: `{snapshot.get('health', {}).get('lab_effective_mode') or snapshot.get('health', {}).get('sandbox_mode')}`",
            f"- Service status: `{snapshot.get('health', {}).get('service_status')}`",
            f"- Preflight status: `{snapshot.get('health', {}).get('preflight_status')}`",
            f"- Watchdog status: `{snapshot.get('health', {}).get('watchdog_status')}`",
            f"- Autonomy lifecycle: `{snapshot.get('health', {}).get('autonomy_lifecycle_status')}`",
            f"- Capability matrix: `{snapshot.get('health', {}).get('capability_matrix_status')}`",
            f"- Soak status: `{snapshot.get('health', {}).get('soak_status')}`",
            f"- Canary status: `{snapshot.get('health', {}).get('canary_status')}`",
            f"- Office flow regression: `{snapshot.get('health', {}).get('office_flow_regression_status')}`",
            f"- Desktop control flow: `{snapshot.get('health', {}).get('desktop_control_flow_status')}`",
            f"- Desktop confirmation expired (24h): `{snapshot.get('health', {}).get('desktop_confirmation_expired_24h')}`",
            f"- Desktop safety events (24h): `{self._format_desktop_safety_events(snapshot.get('desktop_control', {}))}`",
            f"- Autonomy mode: `{snapshot.get('autonomy', {}).get('final_mode')}`",
            f"- Research queue count: `{snapshot.get('autonomy', {}).get('research_queue_count')}`",
            f"- Healthy sources: `{snapshot.get('knowledge_collection', {}).get('healthy_sources')}`",
            f"- Error sources: `{snapshot.get('knowledge_collection', {}).get('error_sources')}`",
        ]

    def _write_weekly_audit(self, snapshot: dict[str, Any], local_now: datetime) -> Path:
        path = self.outputs_dir / f"weekly_runtime_audit_{local_now.strftime('%Y%m%d')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        content = [
            "# Weekly Runtime Audit",
            "",
            f"- Generated at: `{datetime.now(timezone.utc).isoformat()}`",
            f"- Local week token: `{self._week_token(local_now)}`",
            f"- Runtime timezone: `{self.settings.runtime_timezone}`",
            "",
            "## Stability Snapshot",
            "",
            f"- Service status: `{snapshot.get('health', {}).get('service_status')}`",
            f"- Scheduler running: `{snapshot.get('health', {}).get('scheduler_running')}`",
            f"- Maintenance window: `{snapshot.get('health', {}).get('maintenance_window_label')}`",
            f"- Cooldown until: `{snapshot.get('health', {}).get('autonomy_cooldown_until')}`",
            f"- Capability matrix: `{snapshot.get('health', {}).get('capability_matrix_status')}`",
            f"- Soak status: `{snapshot.get('health', {}).get('soak_status')}`",
            f"- Office flow regression: `{snapshot.get('health', {}).get('office_flow_regression_status')}`",
            f"- Desktop control flow: `{snapshot.get('health', {}).get('desktop_control_flow_status')}`",
            f"- Desktop confirmation expired (24h): `{snapshot.get('health', {}).get('desktop_confirmation_expired_24h')}`",
            f"- Desktop safety events (24h): `{self._format_desktop_safety_events(snapshot.get('desktop_control', {}))}`",
            f"- Daily ops overdue: `{snapshot.get('runtime_ops_reports', {}).get('daily_overdue')}`",
            f"- Weekly ops overdue: `{snapshot.get('runtime_ops_reports', {}).get('weekly_overdue')}`",
            f"- Autonomy lifecycle: `{snapshot.get('health', {}).get('autonomy_lifecycle_status')}`",
            "",
            "## Upgrade Readiness",
            "",
            f"- Final autonomy mode: `{snapshot.get('autonomy', {}).get('final_mode')}`",
            f"- Deferred upgrades: `{len(snapshot.get('autonomy', {}).get('deferred_upgrades', []))}`",
            f"- Canary status: `{snapshot.get('health', {}).get('canary_status')}`",
            "",
            "## Knowledge Intake",
            "",
            f"- Source count: `{snapshot.get('knowledge_collection', {}).get('source_count')}`",
            f"- Healthy sources: `{snapshot.get('knowledge_collection', {}).get('healthy_sources')}`",
            f"- Error sources: `{snapshot.get('knowledge_collection', {}).get('error_sources')}`",
            f"- Rejected signals: `{snapshot.get('knowledge_collection', {}).get('rejected_signals')}`",
            "",
            "## Bottlenecks",
            "",
        ]
        bottlenecks = snapshot.get("bottlenecks", [])
        if bottlenecks:
            content.extend(
                [
                    f"- `{item.get('severity', 'medium')}` {item.get('title')}: {item.get('detail')}"
                    for item in bottlenecks[:8]
                ]
            )
        else:
            content.append("- None")
        path.write_text("\n".join(content) + "\n", encoding="utf-8")
        return path

    def _runtime_zone(self) -> ZoneInfo:
        try:
            return ZoneInfo(self.settings.runtime_timezone)
        except ZoneInfoNotFoundError:
            return timezone.utc

    def _week_token(self, local_now: datetime) -> str:
        year, week, _ = local_now.isocalendar()
        return f"{year}-W{week:02d}"

    def _read_existing(self) -> RuntimeOpsReportState:
        if not self.path.exists():
            return RuntimeOpsReportState(
                timezone=self.settings.runtime_timezone,
                daily_summary_hour_local=self.settings.autonomy_daily_summary_hour_local,
                weekly_audit_day_local=self.settings.autonomy_weekly_audit_day_local.upper(),
                weekly_audit_hour_local=self.settings.autonomy_weekly_audit_hour_local,
            )
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return RuntimeOpsReportState(
                timezone=self.settings.runtime_timezone,
                daily_summary_hour_local=self.settings.autonomy_daily_summary_hour_local,
                weekly_audit_day_local=self.settings.autonomy_weekly_audit_day_local.upper(),
                weekly_audit_hour_local=self.settings.autonomy_weekly_audit_hour_local,
            )
        return RuntimeOpsReportState(
            updated_at=payload.get("updated_at"),
            timezone=str(payload.get("timezone") or self.settings.runtime_timezone),
            daily_summary_hour_local=int(payload.get("daily_summary_hour_local") or self.settings.autonomy_daily_summary_hour_local),
            weekly_audit_day_local=str(payload.get("weekly_audit_day_local") or self.settings.autonomy_weekly_audit_day_local.upper()),
            weekly_audit_hour_local=int(payload.get("weekly_audit_hour_local") or self.settings.autonomy_weekly_audit_hour_local),
            latest_daily_report_path=payload.get("latest_daily_report_path"),
            latest_daily_report_generated_at=payload.get("latest_daily_report_generated_at"),
            latest_daily_report_date_local=payload.get("latest_daily_report_date_local"),
            latest_weekly_audit_path=payload.get("latest_weekly_audit_path"),
            latest_weekly_audit_generated_at=payload.get("latest_weekly_audit_generated_at"),
            latest_weekly_audit_week_local=payload.get("latest_weekly_audit_week_local"),
            next_daily_due_at=payload.get("next_daily_due_at"),
            next_weekly_due_at=payload.get("next_weekly_due_at"),
            daily_overdue=bool(payload.get("daily_overdue", False)),
            weekly_overdue=bool(payload.get("weekly_overdue", False)),
        )

    def _write(self, state: RuntimeOpsReportState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=2), encoding="utf-8")

    def _build_runtime_snapshot(self, state: RuntimeOpsReportState) -> dict[str, Any]:
        autonomy_state = self._read_json(self.state_dir / "autonomy_state.json", {})
        research_queue = self._read_json(self.state_dir / "external_research_queue.json", {"items": []})
        source_health = self._read_json(self.state_dir / "source_health.json", {"items": []})
        rejected_signals = self._read_json(self.state_dir / "rejected_signals.json", {"items": []})
        lab_runtime = self._read_json(self.state_dir / "lab_runtime.json", {})
        runtime_preflight = self._read_json(self.state_dir / "runtime_preflight.json", {})
        runtime_watchdog = self._read_json(self.state_dir / "runtime_watchdog_status.json", {})
        autonomy_lifecycle = self._read_json(self.state_dir / "latest_autonomy_lifecycle.json", {})
        runtime_service = self._read_json(self.state_dir / "runtime_service_status.json", {})
        capability_matrix = self._read_json(self.state_dir / "latest_capability_matrix.json", {})
        soak_run = self._read_json(self.state_dir / "latest_soak_run.json", {})
        governance_canary = self._read_json(self.state_dir / "latest_canary_state.json", {})
        office_flow_regression = self._read_json(self.state_dir / "latest_office_flow_regression.json", {})
        desktop_control_flow = self._read_json(self.state_dir / "latest_desktop_control_flow.json", {})
        autonomy_policy = self._read_json(self.state_dir / "autonomy_policy_state.json", {})
        events = read_recent_events(limit=120)
        desktop_confirmation_metrics = self._desktop_confirmation_metrics(datetime.now(timezone.utc))

        source_items = source_health.get("items", [])
        healthy_sources = sum(1 for item in source_items if item.get("status") == "healthy")
        error_sources = sum(1 for item in source_items if item.get("status") == "error")
        latest_paths = {
            "research_pulse_report_path": autonomy_state.get("research_pulse_report_path"),
            "research_agenda_path": autonomy_state.get("research_agenda_path"),
            "self_upgrade_report_path": autonomy_state.get("self_upgrade_report_path"),
            "backlog_path": autonomy_state.get("backlog_path"),
            "office_flow_regression_report_path": office_flow_regression.get("report_path"),
            "desktop_control_flow_report_path": desktop_control_flow.get("report_path"),
        }

        return {
            "health": {
                "lab_effective_mode": lab_runtime.get("effective_mode") or self.settings.lab_sandbox_mode,
                "sandbox_mode": self.settings.lab_sandbox_mode,
                "service_status": runtime_service.get("status", "unknown"),
                "preflight_status": runtime_preflight.get("operational_status") or runtime_preflight.get("overall_status"),
                "watchdog_status": runtime_watchdog.get("status", "unknown"),
                "autonomy_lifecycle_status": autonomy_lifecycle.get("verification_status", "missing"),
                "capability_matrix_status": capability_matrix.get("overall_status", "unknown"),
                "soak_status": soak_run.get("overall_status", "unknown"),
                "canary_status": governance_canary.get("status", "idle"),
                "office_flow_regression_status": office_flow_regression.get("overall_status", "unknown"),
                "desktop_control_flow_status": desktop_control_flow.get("overall_status", "unknown"),
                "desktop_confirmation_expired_24h": desktop_confirmation_metrics.get("expired_count_24h", 0),
                "maintenance_window_label": autonomy_policy.get("maintenance_window_label"),
                "autonomy_cooldown_until": autonomy_policy.get("cooldown_until"),
                "scheduler_running": bool(runtime_service.get("scheduler_running", False)),
            },
            "autonomy": {
                "final_mode": autonomy_state.get("final_mode", "unknown"),
                "research_queue_count": len(research_queue.get("items", [])),
                "deferred_upgrades": autonomy_state.get("deferred_upgrades", []),
                "latest_report_paths": latest_paths,
            },
            "desktop_control": desktop_confirmation_metrics,
            "knowledge_collection": {
                "source_count": len(source_items),
                "healthy_sources": healthy_sources,
                "error_sources": error_sources,
                "rejected_signals": len(rejected_signals.get("items", [])),
            },
            "runtime_ops_reports": asdict(state),
            "bottlenecks": self._build_bottlenecks(
                lab_runtime=lab_runtime,
                runtime_preflight=runtime_preflight,
                runtime_watchdog=runtime_watchdog,
                runtime_service=runtime_service,
                capability_matrix=capability_matrix,
                soak_run=soak_run,
                governance_canary=governance_canary,
                office_flow_regression=office_flow_regression,
                desktop_control_flow=desktop_control_flow,
                desktop_confirmation_metrics=desktop_confirmation_metrics,
                error_sources=error_sources,
                recent_events=events,
            ),
        }

    def _build_bottlenecks(
        self,
        *,
        lab_runtime: dict[str, Any],
        runtime_preflight: dict[str, Any],
        runtime_watchdog: dict[str, Any],
        runtime_service: dict[str, Any],
        capability_matrix: dict[str, Any],
        soak_run: dict[str, Any],
        governance_canary: dict[str, Any],
        office_flow_regression: dict[str, Any],
        desktop_control_flow: dict[str, Any],
        desktop_confirmation_metrics: dict[str, Any],
        error_sources: int,
        recent_events: list[dict[str, Any]],
    ) -> list[dict[str, str]]:
        items: list[dict[str, str]] = []

        if not bool(lab_runtime.get("writable_lab_ready", True)):
            detail = str(lab_runtime.get("reason") or "Writable LAB mode is unavailable.")
            items.append({"severity": "medium", "title": "Writable LAB unavailable", "detail": detail})

        preflight_status = str(runtime_preflight.get("operational_status") or runtime_preflight.get("overall_status") or "")
        if preflight_status in {"blocked", "degraded"}:
            items.append(
                {
                    "severity": "high" if preflight_status == "blocked" else "medium",
                    "title": "Runtime preflight is not healthy",
                    "detail": str(runtime_preflight.get("message") or preflight_status),
                }
            )

        watchdog_status = str(runtime_watchdog.get("status") or "")
        if watchdog_status in {"blocked", "degraded"}:
            items.append(
                {
                    "severity": "high" if watchdog_status == "blocked" else "medium",
                    "title": "Runtime watchdog detected instability",
                    "detail": str(runtime_watchdog.get("message") or watchdog_status),
                }
            )

        service_status = str(runtime_service.get("status") or "")
        if service_status and service_status not in {"healthy", "running", "ok"}:
            items.append(
                {
                    "severity": "medium",
                    "title": "Runtime service is not healthy",
                    "detail": service_status,
                }
            )

        if str(capability_matrix.get("overall_status") or "") == "degraded":
            items.append(
                {
                    "severity": "medium",
                    "title": "Capability matrix is degraded",
                    "detail": "One or more runtime capability suites are failing.",
                }
            )

        soak_status = str(soak_run.get("overall_status") or "")
        if soak_status in {"degraded", "unknown", ""}:
            items.append(
                {
                    "severity": "medium",
                    "title": "Soak coverage is incomplete",
                    "detail": "Recent long-running stability evidence is missing or degraded.",
                }
            )

        if str(governance_canary.get("status") or "") == "active":
            items.append(
                {
                    "severity": "medium",
                    "title": "Canary observation is active",
                    "detail": str(governance_canary.get("candidate_id") or "A candidate is still under observation."),
                }
            )

        office_regression_status = str(office_flow_regression.get("overall_status") or "")
        if office_regression_status in {"degraded", "unknown", ""}:
            items.append(
                {
                    "severity": "high" if office_regression_status == "degraded" else "medium",
                    "title": "Office flow regression is not green",
                    "detail": str(
                        office_flow_regression.get("summary")
                        or "Office assistant MVP regression evidence is missing or degraded."
                    ),
                }
            )

        desktop_control_status = str(desktop_control_flow.get("overall_status") or "")
        if desktop_control_status in {"degraded", "unknown", ""}:
            items.append(
                {
                    "severity": "high" if desktop_control_status == "degraded" else "medium",
                    "title": "Desktop control flow regression is not green",
                    "detail": str(
                        desktop_control_flow.get("summary")
                        or "Desktop control regression evidence is missing or degraded."
                    ),
                }
            )

        desktop_confirmation_expired = int(desktop_confirmation_metrics.get("expired_count_24h") or 0)
        if desktop_confirmation_expired > 0:
            items.append(
                {
                    "severity": "high" if desktop_confirmation_expired >= 3 else "medium",
                    "title": "Desktop confirmation expiry detected",
                    "detail": (
                        f"{desktop_confirmation_expired} desktop confirmation(s) expired in the last 24h. "
                        f"Latest audit: {desktop_confirmation_metrics.get('latest_audit_record_path') or 'n/a'}"
                    ),
                }
            )
        safety_events = desktop_confirmation_metrics.get("safety_events_24h") or {}
        foreground_mismatch_count = int(safety_events.get("foreground_window_mismatch") or 0)
        if foreground_mismatch_count > 0:
            items.append(
                {
                    "severity": "medium",
                    "title": "Desktop foreground mismatch detected",
                    "detail": f"{foreground_mismatch_count} desktop action(s) were blocked because the foreground window did not match the intended target.",
                }
            )
        ambiguous_target_count = int(safety_events.get("ambiguous_target") or 0)
        if ambiguous_target_count > 0:
            items.append(
                {
                    "severity": "medium",
                    "title": "Desktop ambiguous target blocked",
                    "detail": f"{ambiguous_target_count} desktop action(s) were blocked because multiple visible targets matched.",
                }
            )
        detached_count = int(safety_events.get("desktop_session_detached") or 0)
        if detached_count > 0:
            items.append(
                {
                    "severity": "high",
                    "title": "Desktop session detached",
                    "detail": f"{detached_count} desktop action(s) could not proceed because the GUI runtime was not attached to the active desktop session.",
                }
            )
        target_not_visible_count = int(safety_events.get("target_not_visible") or 0)
        if target_not_visible_count > 0:
            items.append(
                {
                    "severity": "medium",
                    "title": "Desktop target visibility issues detected",
                    "detail": f"{target_not_visible_count} desktop action(s) could not find the requested target in the visible UI state.",
                }
            )

        if error_sources > 0:
            items.append(
                {
                    "severity": "medium",
                    "title": "Knowledge source intake has failures",
                    "detail": f"{error_sources} source(s) failed during the latest intake window.",
                }
            )

        recent_error_count = sum(1 for item in recent_events if item.get("kind") == "error")
        if recent_error_count:
            items.append(
                {
                    "severity": "high",
                    "title": "Recent runtime errors detected",
                    "detail": f"{recent_error_count} error event(s) were recorded recently.",
                }
            )

        return items[:8]

    def _desktop_confirmation_metrics(self, now_utc: datetime) -> dict[str, Any]:
        history_path = self.state_dir / "tool_execution_history.jsonl"
        audit_dir = self.state_dir / "action_audit" / "desktop"
        expired_count_24h = 0
        safety_events_24h = {
            "desktop_confirmation_expired": 0,
            "desktop_session_detached": 0,
            "foreground_window_mismatch": 0,
            "ambiguous_target": 0,
            "target_not_visible": 0,
        }
        latest_identity_mismatch_at: str | None = None
        latest_safety_event_at: str | None = None
        latest_audit_record_path: str | None = None
        threshold = now_utc - timedelta(hours=24)
        if history_path.exists():
            try:
                with history_path.open("r", encoding="utf-8") as handle:
                    for line in handle:
                        raw = str(line or "").strip()
                        if not raw:
                            continue
                        try:
                            item = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        evidence = (((item.get("output") or {}).get("evidence")) or {}) if isinstance(item, dict) else {}
                        if not isinstance(evidence, dict):
                            continue
                        safety_event = str(evidence.get("safety_event") or "").strip()
                        updated_at_raw = str(item.get("updated_at") or "").strip()
                        updated_at = self._parse_iso_datetime(updated_at_raw)
                        if updated_at is None:
                            continue
                        if safety_event in safety_events_24h:
                            if latest_safety_event_at is None or updated_at_raw > str(latest_safety_event_at):
                                latest_safety_event_at = updated_at_raw
                            if updated_at >= threshold:
                                safety_events_24h[safety_event] += 1
                        if not bool(evidence.get("identity_mismatch")):
                            continue
                        if latest_identity_mismatch_at is None or updated_at_raw > str(latest_identity_mismatch_at):
                            latest_identity_mismatch_at = updated_at_raw
                        if updated_at >= threshold:
                            expired_count_24h += 1
            except OSError:
                pass
        if audit_dir.exists():
            try:
                candidates = sorted(audit_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
                if candidates:
                    latest_audit_record_path = str(candidates[0])
            except OSError:
                latest_audit_record_path = None
        return {
            "expired_count_24h": expired_count_24h,
            "safety_events_24h": safety_events_24h,
            "latest_identity_mismatch_at": latest_identity_mismatch_at,
            "latest_safety_event_at": latest_safety_event_at,
            "latest_audit_record_path": latest_audit_record_path,
        }

    def _parse_iso_datetime(self, value: str) -> datetime | None:
        text = str(value or "").strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return None

    def _format_desktop_safety_events(self, desktop_control: dict[str, Any]) -> str:
        events = desktop_control.get("safety_events_24h") or {}
        if not isinstance(events, dict):
            return "none"
        ordered = [
            ("desktop_confirmation_expired", "confirm_expired"),
            ("foreground_window_mismatch", "foreground_mismatch"),
            ("ambiguous_target", "ambiguous_target"),
            ("target_not_visible", "target_not_visible"),
            ("desktop_session_detached", "session_detached"),
        ]
        active = [f"{label}:{int(events.get(key) or 0)}" for key, label in ordered if int(events.get(key) or 0) > 0]
        return ", ".join(active) if active else "none"

    def _read_json(self, path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return default
