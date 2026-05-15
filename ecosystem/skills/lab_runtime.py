from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings


@dataclass
class LabRuntimeStatus:
    requested_mode: str
    effective_mode: str
    docker_image: str
    docker_binary_available: bool
    docker_daemon_available: bool
    docker_version: str | None
    docker_image_available: bool
    wsl_backend_available: bool | None
    wsl_backend_reason: str | None
    writable_lab_ready: bool
    supports_self_mutation: bool
    reason: str


class LabRuntimeInspector:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir

    def inspect(self, *, requested_mode: str, docker_image: str, persist: bool = True) -> tuple[LabRuntimeStatus, str]:
        requested_mode = str(requested_mode or "subprocess").strip().lower() or "subprocess"
        docker_binary_available = self._docker_binary_available()
        if requested_mode != "docker":
            status = LabRuntimeStatus(
                requested_mode=requested_mode,
                effective_mode="subprocess",
                docker_image=docker_image,
                docker_binary_available=docker_binary_available,
                docker_daemon_available=False,
                docker_version=None,
                docker_image_available=(
                    self._docker_image_available(docker_image) if docker_binary_available else False
                ),
                wsl_backend_available=None,
                wsl_backend_reason=None,
                writable_lab_ready=False,
                supports_self_mutation=False,
                reason="docker_mode_not_requested",
            )
            return status, self._state_path(status, persist=persist)

        try:
            completed = subprocess.run(
                ["docker", "version", "--format", "{{json .}}"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except FileNotFoundError:
            status = LabRuntimeStatus(
                requested_mode="docker",
                effective_mode="subprocess",
                docker_image=docker_image,
                docker_binary_available=False,
                docker_daemon_available=False,
                docker_version=None,
                docker_image_available=False,
                wsl_backend_available=False,
                wsl_backend_reason="wsl_missing",
                writable_lab_ready=False,
                supports_self_mutation=False,
                reason="docker_cli_missing",
            )
            return status, self._state_path(status, persist=persist)
        except subprocess.TimeoutExpired:
            status = LabRuntimeStatus(
                requested_mode="docker",
                effective_mode="subprocess",
                docker_image=docker_image,
                docker_binary_available=True,
                docker_daemon_available=False,
                docker_version=None,
                docker_image_available=False,
                wsl_backend_available=None,
                wsl_backend_reason="wsl_status_unknown",
                writable_lab_ready=False,
                supports_self_mutation=False,
                reason="docker_version_timeout",
            )
            return status, self._state_path(status, persist=persist)

        if completed.returncode != 0:
            stderr = (completed.stderr or "").strip()
            wsl_available, wsl_reason = self._wsl_backend_status()
            reason = stderr or "docker_daemon_unavailable"
            if wsl_reason:
                reason = f"{reason} | {wsl_reason}"
            status = LabRuntimeStatus(
                requested_mode="docker",
                effective_mode="subprocess",
                docker_image=docker_image,
                docker_binary_available=True,
                docker_daemon_available=False,
                docker_version=None,
                docker_image_available=False,
                wsl_backend_available=wsl_available,
                wsl_backend_reason=wsl_reason,
                writable_lab_ready=False,
                supports_self_mutation=False,
                reason=reason,
            )
            return status, self._state_path(status, persist=persist)

        version = self._parse_version(completed.stdout)
        docker_image_available = self._docker_image_available(docker_image)
        wsl_available, wsl_reason = self._wsl_backend_status()
        if not docker_image_available:
            status = LabRuntimeStatus(
                requested_mode="docker",
                effective_mode="subprocess",
                docker_image=docker_image,
                docker_binary_available=True,
                docker_daemon_available=True,
                docker_version=version,
                docker_image_available=False,
                wsl_backend_available=wsl_available,
                wsl_backend_reason=wsl_reason,
                writable_lab_ready=False,
                supports_self_mutation=False,
                reason="docker_image_missing",
            )
            return status, self._state_path(status, persist=persist)

        status = LabRuntimeStatus(
            requested_mode="docker",
            effective_mode="docker",
            docker_image=docker_image,
            docker_binary_available=True,
            docker_daemon_available=True,
            docker_version=version,
            docker_image_available=True,
            wsl_backend_available=wsl_available,
            wsl_backend_reason=wsl_reason,
            writable_lab_ready=True,
            supports_self_mutation=True,
            reason="docker_ready",
        )
        return status, self._state_path(status, persist=persist)

    def _state_path(self, status: LabRuntimeStatus, *, persist: bool) -> str:
        path = self.state_dir / "lab_runtime.json"
        if not persist:
            return str(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            **asdict(status),
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _docker_binary_available(self) -> bool:
        try:
            completed = subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            return completed.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def _docker_image_available(self, docker_image: str) -> bool:
        try:
            completed = subprocess.run(
                ["docker", "image", "inspect", docker_image],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            return completed.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return False

    def _parse_version(self, stdout: str) -> str | None:
        text = self._normalize_cli_text(stdout)
        if not text:
            return None
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return None
        client = payload.get("Client") if isinstance(payload, dict) else None
        if isinstance(client, dict):
            return str(client.get("Version") or "") or None
        return None

    def _wsl_backend_status(self) -> tuple[bool | None, str | None]:
        try:
            completed = subprocess.run(
                ["wsl", "--status"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except FileNotFoundError:
            return False, "wsl_missing"
        except subprocess.TimeoutExpired:
            return False, "wsl_status_timeout"

        stdout = self._normalize_cli_text(completed.stdout)
        stderr = self._normalize_cli_text(completed.stderr)
        detail = stderr or stdout or None
        if completed.returncode == 0:
            return True, detail
        return False, detail

    def _normalize_cli_text(self, raw: str | None) -> str:
        text = (raw or "").replace("\x00", "").replace("\r", " ").replace("\n", " ").strip()
        return " ".join(text.split())