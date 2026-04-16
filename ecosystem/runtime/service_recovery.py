from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.runtime.windows_startup import WindowsStartupLauncherManager


@dataclass
class RuntimeServiceRecoveryReport:
    updated_at: str
    overall_status: str
    reason: str
    task_name: str
    task_state: str
    service_status: str | None
    health_url: str
    health_reachable: bool
    start_attempted: bool
    start_succeeded: bool
    start_detail: str | None
    recovery_action: str
    trigger_reason: str
    login_autostart_ready: bool
    login_autostart_mode: str
    runtime_startup_launcher_state: str
    recovery_startup_launcher_state: str


class RuntimeServiceRecoveryManager:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "runtime_service_recovery.json"
        self.service_state_path = self.state_dir / "runtime_service_status.json"

    def run(
        self,
        *,
        trigger_reason: str = "manual",
        start_if_needed: bool = False,
        wait_after_start_seconds: int | None = None,
    ) -> dict[str, Any]:
        wait_after_start_seconds = max(
            1,
            int(
                wait_after_start_seconds
                if wait_after_start_seconds is not None
                else self.settings.service_recovery_start_grace_seconds
            ),
        )
        health_url = f"http://127.0.0.1:{self.settings.service_port}/health"
        service_status = self._read_json(self.service_state_path, {}).get("status")
        task_name = self.settings.service_task_name
        task_state = self._scheduled_task_state(task_name)
        health_reachable = self._health_reachable(health_url)
        (
            runtime_startup_launcher_state,
            recovery_startup_launcher_state,
            login_autostart_mode,
            login_autostart_ready,
        ) = self._login_autostart_status(task_state=task_state)

        start_attempted = False
        start_succeeded = False
        start_detail: str | None = None
        recovery_action = "noop"
        overall_status = "healthy" if health_reachable else "degraded"
        reason = "service_healthy" if health_reachable else "service_unreachable"

        if not health_reachable and start_if_needed:
            start_attempted = True
            start_succeeded, start_detail, recovery_action = self._attempt_recovery_start(task_name, task_state)
            if start_succeeded:
                task_state = self._scheduled_task_state(task_name)
                health_reachable = self._wait_for_service(health_url, wait_after_start_seconds)
                service_status = self._read_json(self.service_state_path, {}).get("status")
                if health_reachable:
                    overall_status = "recovered"
                    if recovery_action == "start_direct_supervisor":
                        reason = "service_recovered_via_direct_supervisor_start"
                    else:
                        reason = "service_recovered_via_task_start"
                else:
                    overall_status = "blocked"
                    if recovery_action == "start_direct_supervisor":
                        reason = "service_not_recovered_after_direct_supervisor_start"
                    else:
                        reason = "service_not_recovered_after_task_start"
            else:
                overall_status = "blocked"
                if recovery_action == "start_direct_supervisor":
                    reason = "direct_supervisor_start_failed"
                else:
                    reason = "scheduled_task_start_failed"
        elif not health_reachable and str(task_state).lower() in {"running", "queued"}:
            overall_status = "degraded"
            reason = "task_running_but_service_unreachable"
        elif not health_reachable and str(task_state).lower() not in {"running", "queued"}:
            overall_status = "degraded"
            reason = "task_not_running"

        report = RuntimeServiceRecoveryReport(
            updated_at=datetime.now(timezone.utc).isoformat(),
            overall_status=overall_status,
            reason=reason,
            task_name=task_name,
            task_state=task_state,
            service_status=str(service_status) if service_status is not None else None,
            health_url=health_url,
            health_reachable=health_reachable,
            start_attempted=start_attempted,
            start_succeeded=start_succeeded,
            start_detail=start_detail,
            recovery_action=recovery_action,
            trigger_reason=trigger_reason,
            login_autostart_ready=login_autostart_ready,
            login_autostart_mode=login_autostart_mode,
            runtime_startup_launcher_state=runtime_startup_launcher_state,
            recovery_startup_launcher_state=recovery_startup_launcher_state,
        )
        payload = asdict(report)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "reason": "recovery_not_run",
                "path": str(self.path),
            }
        payload = self._read_json(self.path, {})
        payload["path"] = str(self.path)
        return payload

    def _attempt_recovery_start(self, task_name: str, task_state: str) -> tuple[bool, str | None, str]:
        task_state_normalized = str(task_state or "unknown").strip().lower()
        details: list[str] = []
        if task_state_normalized != "missing":
            success, detail = self._start_scheduled_task(task_name)
            if success:
                return True, detail, "start_scheduled_task"
            if detail:
                details.append(detail)
        else:
            details.append("Scheduled task is missing.")

        success, detail = self._start_direct_supervisor()
        if success:
            return True, self._merge_details(details, detail), "start_direct_supervisor"
        if detail:
            details.append(detail)
        return False, self._merge_details(details), "start_direct_supervisor"

    def _health_reachable(self, health_url: str) -> bool:
        try:
            with urllib.request.urlopen(health_url, timeout=5) as response:
                return int(getattr(response, "status", 0) or 0) == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def _wait_for_service(self, health_url: str, wait_after_start_seconds: int) -> bool:
        deadline = time.monotonic() + max(1, int(wait_after_start_seconds))
        while True:
            if self._health_reachable(health_url):
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(1)

    def _scheduled_task_state(self, task_name: str) -> str:
        state = self._scheduled_task_state_via_powershell(task_name)
        if state not in {"unknown", "missing"}:
            return state
        fallback_state = self._scheduled_task_state_via_schtasks(task_name)
        return fallback_state if fallback_state != "unknown" else state

    def _scheduled_task_state_via_powershell(self, task_name: str) -> str:
        command = [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            (
                f"$task = Get-ScheduledTask -TaskName '{task_name}' -ErrorAction SilentlyContinue; "
                "if ($null -eq $task) { 'missing' } else { $task.State.ToString() }"
            ),
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return "unknown"
        state = (completed.stdout or completed.stderr or "").strip()
        return state or "unknown"

    def _scheduled_task_state_via_schtasks(self, task_name: str) -> str:
        command = ["schtasks.exe", "/Query", "/TN", task_name, "/FO", "LIST", "/V"]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return "unknown"
        output = "\n".join(part for part in (completed.stdout, completed.stderr) if part).strip()
        if not output:
            return "unknown"
        lowered = output.lower()
        if "cannot find the file specified" in lowered or "error:" in lowered and "cannot find" in lowered:
            return "missing"
        for line in output.splitlines():
            label, _, value = line.partition(":")
            if label.strip().lower() == "status":
                status = value.strip()
                return status or "unknown"
        return "unknown"

    def _start_scheduled_task(self, task_name: str) -> tuple[bool, str]:
        command = [
            "powershell.exe",
            "-NoProfile",
            "-Command",
            f"Start-ScheduledTask -TaskName '{task_name}' -ErrorAction Stop",
        ]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        detail = (completed.stdout or completed.stderr or "").strip()
        if completed.returncode == 0:
            return True, detail or "Start-ScheduledTask succeeded."
        fallback_success, fallback_detail = self._start_scheduled_task_via_schtasks(task_name)
        if fallback_success:
            return True, self._merge_details([detail], fallback_detail)
        return False, self._merge_details([detail, fallback_detail]) or f"exit={completed.returncode}"

    def _start_scheduled_task_via_schtasks(self, task_name: str) -> tuple[bool, str]:
        command = ["schtasks.exe", "/Run", "/TN", task_name]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return False, str(exc)
        detail = (completed.stdout or completed.stderr or "").strip()
        return completed.returncode == 0, detail or f"schtasks exit={completed.returncode}"

    def _start_direct_supervisor(self) -> tuple[bool, str]:
        script_path = self.settings.root_dir / "scripts" / "run_runtime_service.ps1"
        if not script_path.exists():
            return False, f"Supervisor script is missing: {script_path}"

        command = [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
        ]
        creationflags = 0
        for flag_name in ("DETACHED_PROCESS", "CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW"):
            creationflags |= int(getattr(subprocess, flag_name, 0))
        popen_kwargs: dict[str, Any] = {
            "cwd": str(self.settings.root_dir),
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if creationflags:
            popen_kwargs["creationflags"] = creationflags
        if os.name == "nt":
            popen_kwargs["close_fds"] = True
        try:
            subprocess.Popen(command, **popen_kwargs)
        except (FileNotFoundError, OSError) as exc:
            return False, str(exc)
        return True, f"Started runtime supervisor directly from {script_path}"

    def _login_autostart_status(self, *, task_state: str) -> tuple[str, str, str, bool]:
        runtime_name = str(getattr(self.settings, "service_task_name", "JARVIS Runtime Stack"))
        recovery_name = str(getattr(self.settings, "service_recovery_task_name", "JARVIS Runtime Recovery"))
        runtime_state = "unknown"
        recovery_state = "unknown"
        try:
            payload = WindowsStartupLauncherManager(state_dir=self.state_dir).status(
                names=[runtime_name, recovery_name]
            )
            items = {
                str(item.get("name")): item
                for item in payload.get("items", [])
                if isinstance(item, dict) and item.get("name") is not None
            }
            runtime_state = str(items.get(runtime_name, {}).get("launcher_state", runtime_state))
            recovery_state = str(items.get(recovery_name, {}).get("launcher_state", recovery_state))
        except OSError:
            pass

        task_state_normalized = str(task_state or "unknown").strip().lower()
        task_available = task_state_normalized not in {"", "missing", "unknown", "disabled"}
        runtime_active = runtime_state == "active"
        if task_available and runtime_active:
            return runtime_state, recovery_state, "scheduled_task_and_startup_launcher", True
        if task_available:
            return runtime_state, recovery_state, "scheduled_task", True
        if runtime_active:
            return runtime_state, recovery_state, "startup_launcher", True
        return runtime_state, recovery_state, "missing", False

    def _read_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return default

    def _merge_details(self, details: list[str | None], final_detail: str | None = None) -> str | None:
        parts = [str(detail).strip() for detail in details if str(detail or "").strip()]
        if str(final_detail or "").strip():
            parts.append(str(final_detail).strip())
        if not parts:
            return None
        return " | ".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recover the runtime service by starting the scheduled task if needed.")
    parser.add_argument("--reason", default="manual", help="Why the recovery check was triggered.")
    parser.add_argument("--start-if-needed", action="store_true", help="Start the runtime scheduled task when service is down.")
    parser.add_argument("--wait-seconds", type=int, default=None, help="Grace wait after starting the task.")
    args = parser.parse_args()

    payload = RuntimeServiceRecoveryManager().run(
        trigger_reason=args.reason,
        start_if_needed=args.start_if_needed,
        wait_after_start_seconds=args.wait_seconds,
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["overall_status"] in {"healthy", "recovered"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
