from __future__ import annotations

import ctypes
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _process_session_id(pid: int | None = None) -> int | None:
    if os.name != "nt":
        return None
    kernel32 = getattr(ctypes, "windll", None)
    if kernel32 is None:
        return None
    session_id = ctypes.c_uint()
    process_id = int(pid or os.getpid())
    try:
        success = ctypes.windll.kernel32.ProcessIdToSessionId(process_id, ctypes.byref(session_id))
    except AttributeError:
        return None
    if not success:
        return None
    return int(session_id.value)


def _active_console_session_id() -> int | None:
    if os.name != "nt":
        return None
    try:
        session_id = int(ctypes.windll.kernel32.WTSGetActiveConsoleSessionId())
    except AttributeError:
        return None
    if session_id < 0 or session_id == 0xFFFFFFFF:
        return None
    return session_id


def _read_json(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(f"{path.suffix}.tmp")
    serialized = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        temp_path.write_text(serialized, encoding="utf-8")
        temp_path.replace(path)
    except PermissionError:
        path.write_text(serialized, encoding="utf-8")
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass


class GuiBrokerClient:
    def __init__(self, *, state_dir: Path, freshness_seconds: float = 15.0) -> None:
        self.state_dir = state_dir
        self.freshness_seconds = max(1.0, freshness_seconds)
        self.base_dir = self.state_dir / "gui_broker"
        self.requests_dir = self.base_dir / "requests"
        self.responses_dir = self.base_dir / "responses"
        self.archive_dir = self.base_dir / "archive"
        self.status_path = self.base_dir / "status.json"
        for path in (self.requests_dir, self.responses_dir, self.archive_dir):
            path.mkdir(parents=True, exist_ok=True)

    def snapshot(self) -> dict[str, Any]:
        if not self.status_path.exists():
            return {
                "updated_at": None,
                "status": "missing",
                "available": False,
                "detail": "GUI broker status has not been written yet.",
                "path": str(self.status_path),
            }
        payload = _read_json(self.status_path)
        payload["available"] = self.is_available(snapshot=payload)
        payload["path"] = str(self.status_path)
        return payload

    def is_available(self, *, snapshot: dict[str, Any] | None = None) -> bool:
        payload = snapshot or _read_json(self.status_path)
        if not payload:
            return False
        if str(payload.get("status") or "").strip().lower() != "running":
            return False
        updated_at = str(payload.get("updated_at") or "").strip()
        if not updated_at:
            return False
        try:
            updated = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
        except ValueError:
            return False
        age_seconds = (datetime.now(timezone.utc) - updated.astimezone(timezone.utc)).total_seconds()
        return age_seconds <= self.freshness_seconds

    def submit(self, request_payload: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        timeout_seconds = max(1, int(timeout_seconds))
        request_id = f"gui-broker-{uuid4().hex[:16]}"
        request_path = self.requests_dir / f"{request_id}.json"
        response_path = self.responses_dir / f"{request_id}.json"
        envelope = {
            "request_id": request_id,
            "created_at": _utc_now(),
            "timeout_seconds": timeout_seconds,
            "request": request_payload,
        }
        _write_json(request_path, envelope)
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            if response_path.exists():
                payload = _read_json(response_path)
                if payload:
                    return payload
            time.sleep(0.2)
        raise RuntimeError(f"GUI broker timed out waiting for response: {request_id}")


class GuiBrokerService:
    def __init__(
        self,
        *,
        state_dir: Path,
        process_request: Callable[[dict[str, Any]], dict[str, Any]],
        poll_interval_seconds: float = 0.25,
        heartbeat_interval_seconds: float = 2.0,
    ) -> None:
        self.state_dir = state_dir
        self.process_request = process_request
        self.poll_interval_seconds = max(0.05, poll_interval_seconds)
        self.heartbeat_interval_seconds = max(0.5, heartbeat_interval_seconds)
        self.client = GuiBrokerClient(state_dir=state_dir)
        self._last_heartbeat = 0.0

    def run_forever(self) -> None:
        self._write_status(status="running", detail="GUI broker is active.")
        while True:
            self._heartbeat()
            self.process_pending_once()
            time.sleep(self.poll_interval_seconds)

    def process_pending_once(self) -> int:
        processed = 0
        for request_path in sorted(self.client.requests_dir.glob("*.json")):
            response_path = self.client.responses_dir / request_path.name
            if response_path.exists():
                continue
            self._process_request_file(request_path)
            processed += 1
        if processed == 0:
            self._heartbeat()
        return processed

    def _process_request_file(self, request_path: Path) -> None:
        envelope = _read_json(request_path)
        request_id = str(envelope.get("request_id") or request_path.stem)
        request_payload = envelope.get("request") or {}
        timeout_seconds = int(envelope.get("timeout_seconds") or 30)
        try:
            result = self.process_request(dict(request_payload))
            response_payload = {
                "request_id": request_id,
                "updated_at": _utc_now(),
                "status": str(result.get("status") or "failed"),
                "detail": str(result.get("detail") or ""),
                "evidence": dict(result.get("evidence") or {}),
                "failure_category": result.get("failure_category"),
            }
        except Exception as exc:
            response_payload = {
                "request_id": request_id,
                "updated_at": _utc_now(),
                "status": "failed",
                "detail": str(exc),
                "evidence": {},
                "failure_category": "tool_unavailable",
            }
        response_payload["timeout_seconds"] = timeout_seconds
        _write_json(self.client.responses_dir / f"{request_id}.json", response_payload)
        self._heartbeat()

    def _heartbeat(self) -> None:
        now_monotonic = time.monotonic()
        if now_monotonic - self._last_heartbeat < self.heartbeat_interval_seconds:
            return
        self._last_heartbeat = now_monotonic
        self._write_status(status="running", detail="GUI broker heartbeat is healthy.")

    def _write_status(self, *, status: str, detail: str) -> None:
        pending_requests = sum(
            1
            for request_path in self.client.requests_dir.glob("*.json")
            if not (self.client.responses_dir / request_path.name).exists()
        )
        session_id = _process_session_id()
        active_console_session_id = _active_console_session_id()
        payload = {
            "updated_at": _utc_now(),
            "status": status,
            "detail": detail,
            "pid": os.getpid(),
            "session_name": os.getenv("SESSIONNAME"),
            "session_id": session_id,
            "active_console_session_id": active_console_session_id,
            "attached_to_active_session": (
                session_id is not None
                and active_console_session_id is not None
                and session_id == active_console_session_id
            ),
            "requests_pending": pending_requests,
        }
        _write_json(self.client.status_path, payload)
