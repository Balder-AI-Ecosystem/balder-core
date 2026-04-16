from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.execution.lab_runtime import LabRuntimeInspector


@dataclass
class RuntimeBootstrapReport:
    updated_at: str
    overall_status: str
    reason: str
    requested_mode: str
    docker_requested: bool
    docker_ready: bool
    bootstrap_needed: bool
    action: str
    action_succeeded: bool
    action_detail: str | None
    attempts: int
    wait_seconds: int
    poll_seconds: int
    effective_mode: str
    lab_runtime_reason: str
    lab_runtime_path: str | None
    trigger_reason: str


class RuntimeBootstrapManager:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "runtime_bootstrap_status.json"
        self.lab_runtime = LabRuntimeInspector(state_dir=self.state_dir)

    def run(
        self,
        *,
        reason: str = "manual",
        wait_seconds: int | None = None,
        poll_seconds: int | None = None,
        attempt_start_docker_desktop: bool | None = None,
    ) -> dict:
        wait_seconds = int(
            wait_seconds
            if wait_seconds is not None
            else getattr(self.settings, "service_bootstrap_wait_seconds", 45)
        )
        poll_seconds = int(
            poll_seconds
            if poll_seconds is not None
            else getattr(self.settings, "service_bootstrap_poll_seconds", 3)
        )
        poll_seconds = max(1, poll_seconds)
        bootstrap_enabled = bool(getattr(self.settings, "service_bootstrap_enabled", True))
        attempt_start = bool(
            attempt_start_docker_desktop
            if attempt_start_docker_desktop is not None
            else getattr(self.settings, "service_bootstrap_attempt_start_docker_desktop", True)
        )
        requested_mode = str(getattr(self.settings, "lab_sandbox_mode", "subprocess"))
        docker_requested = requested_mode == "docker"

        if not bootstrap_enabled:
            return self._write(
                RuntimeBootstrapReport(
                    updated_at=datetime.now(timezone.utc).isoformat(),
                    overall_status="disabled",
                    reason="runtime_bootstrap_disabled",
                    requested_mode=requested_mode,
                    docker_requested=docker_requested,
                    docker_ready=False,
                    bootstrap_needed=False,
                    action="disabled",
                    action_succeeded=False,
                    action_detail="Runtime bootstrap is disabled in runtime.json.",
                    attempts=0,
                    wait_seconds=wait_seconds,
                    poll_seconds=poll_seconds,
                    effective_mode="subprocess",
                    lab_runtime_reason="runtime_bootstrap_disabled",
                    lab_runtime_path=None,
                    trigger_reason=reason,
                )
            )

        status, runtime_path = self.lab_runtime.inspect(
            requested_mode=requested_mode,
            docker_image=self.settings.lab_docker_image,
        )
        if not docker_requested:
            return self._write(
                RuntimeBootstrapReport(
                    updated_at=datetime.now(timezone.utc).isoformat(),
                    overall_status="skipped",
                    reason="docker_lab_not_requested",
                    requested_mode=requested_mode,
                    docker_requested=False,
                    docker_ready=False,
                    bootstrap_needed=False,
                    action="skipped",
                    action_succeeded=False,
                    action_detail="Docker LAB is not requested for this runtime.",
                    attempts=0,
                    wait_seconds=wait_seconds,
                    poll_seconds=poll_seconds,
                    effective_mode=status.effective_mode,
                    lab_runtime_reason=status.reason,
                    lab_runtime_path=runtime_path,
                    trigger_reason=reason,
                )
            )

        if status.writable_lab_ready:
            return self._write(
                RuntimeBootstrapReport(
                    updated_at=datetime.now(timezone.utc).isoformat(),
                    overall_status="healthy",
                    reason="docker_lab_ready",
                    requested_mode=requested_mode,
                    docker_requested=True,
                    docker_ready=True,
                    bootstrap_needed=False,
                    action="noop",
                    action_succeeded=True,
                    action_detail="Docker LAB is already ready.",
                    attempts=0,
                    wait_seconds=wait_seconds,
                    poll_seconds=poll_seconds,
                    effective_mode=status.effective_mode,
                    lab_runtime_reason=status.reason,
                    lab_runtime_path=runtime_path,
                    trigger_reason=reason,
                )
            )

        action = "observe_only"
        action_succeeded = False
        action_detail = "Docker LAB is not ready and bootstrap start is disabled."
        if attempt_start:
            action = "start_docker_desktop"
            action_succeeded, action_detail = self._start_docker_desktop()

        probe_count = max(1, int(math.ceil(wait_seconds / poll_seconds)))
        last_status = status
        last_runtime_path = runtime_path
        for attempt in range(1, probe_count + 1):
            if attempt > 1:
                time.sleep(poll_seconds)
            last_status, last_runtime_path = self.lab_runtime.inspect(
                requested_mode=requested_mode,
                docker_image=self.settings.lab_docker_image,
            )
            if last_status.writable_lab_ready:
                return self._write(
                    RuntimeBootstrapReport(
                        updated_at=datetime.now(timezone.utc).isoformat(),
                        overall_status="healthy",
                        reason="docker_lab_recovered",
                        requested_mode=requested_mode,
                        docker_requested=True,
                        docker_ready=True,
                        bootstrap_needed=True,
                        action=action,
                        action_succeeded=action_succeeded,
                        action_detail=action_detail,
                        attempts=attempt,
                        wait_seconds=wait_seconds,
                        poll_seconds=poll_seconds,
                        effective_mode=last_status.effective_mode,
                        lab_runtime_reason=last_status.reason,
                        lab_runtime_path=last_runtime_path,
                        trigger_reason=reason,
                    )
                )

        return self._write(
            RuntimeBootstrapReport(
                updated_at=datetime.now(timezone.utc).isoformat(),
                overall_status="blocked",
                reason="docker_lab_not_ready_after_bootstrap",
                requested_mode=requested_mode,
                docker_requested=True,
                docker_ready=False,
                bootstrap_needed=True,
                action=action,
                action_succeeded=action_succeeded,
                action_detail=action_detail,
                attempts=probe_count,
                wait_seconds=wait_seconds,
                poll_seconds=poll_seconds,
                effective_mode=last_status.effective_mode,
                lab_runtime_reason=last_status.reason,
                lab_runtime_path=last_runtime_path,
                trigger_reason=reason,
            )
        )

    def _start_docker_desktop(self) -> tuple[bool, str]:
        try:
            completed = subprocess.run(
                ["docker", "desktop", "start"],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            return self._start_docker_desktop_via_executable(f"docker desktop start failed: {exc}")

        detail = self._normalize_cli_text(completed.stdout) or self._normalize_cli_text(completed.stderr)
        if completed.returncode == 0:
            return True, detail or "docker desktop start requested"
        return self._start_docker_desktop_via_executable(
            detail or f"docker desktop start exited with code {completed.returncode}"
        )

    def _start_docker_desktop_via_executable(self, fallback_detail: str) -> tuple[bool, str]:
        candidates = [
            Path(os.getenv("ProgramFiles", "")) / "Docker" / "Docker" / "Docker Desktop.exe",
            Path(os.getenv("ProgramW6432", "")) / "Docker" / "Docker" / "Docker Desktop.exe",
            Path(os.getenv("LocalAppData", "")) / "Programs" / "Docker" / "Docker Desktop.exe",
        ]
        for candidate in candidates:
            if not str(candidate):
                continue
            if candidate.exists():
                try:
                    subprocess.Popen(
                        [str(candidate)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                    return True, f"Started Docker Desktop executable at {candidate}"
                except OSError as exc:
                    return False, f"{fallback_detail} | failed to start {candidate}: {exc}"
        return False, fallback_detail

    def _write(self, report: RuntimeBootstrapReport) -> dict:
        payload = asdict(report)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def _normalize_cli_text(self, raw: str | None) -> str:
        text = (raw or "").replace("\x00", "").replace("\r", " ").replace("\n", " ").strip()
        return " ".join(text.split())


def main() -> int:
    parser = argparse.ArgumentParser(description="Warm Docker-backed LAB before the runtime API starts.")
    parser.add_argument("--reason", default="manual", help="Why the bootstrap was requested.")
    parser.add_argument("--wait-seconds", type=int, default=None, help="Max time to wait for Docker LAB readiness.")
    parser.add_argument("--poll-seconds", type=int, default=None, help="Polling interval while waiting.")
    parser.add_argument(
        "--skip-start-docker-desktop",
        action="store_true",
        help="Do not attempt to start Docker Desktop; only observe current readiness.",
    )
    args = parser.parse_args()

    payload = RuntimeBootstrapManager().run(
        reason=args.reason,
        wait_seconds=args.wait_seconds,
        poll_seconds=args.poll_seconds,
        attempt_start_docker_desktop=not args.skip_start_docker_desktop,
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["overall_status"] in {"healthy", "skipped", "disabled"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
