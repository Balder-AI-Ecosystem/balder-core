from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts.kernel import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.observability.events import emit_event


class LocalIoTDeviceSimulator:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = Path(state_dir or settings.state_dir)
        self.path = self.state_dir / "iot_devices_state.json"

    def snapshot(self) -> dict[str, Any]:
        payload = self._read_state()
        if payload:
            return payload
        payload = self._default_state()
        self._write_state(payload)
        return payload

    def read_device(self, device_id: str) -> dict[str, Any] | None:
        payload = self.snapshot()
        for item in payload.get("devices", []):
            if str(item.get("device_id") or "").strip() == str(device_id or "").strip():
                return dict(item)
        return None

    def actuate_device(self, device_id: str, desired_state: dict[str, Any]) -> dict[str, Any] | None:
        payload = self.snapshot()
        devices = list(payload.get("devices", []))
        for index, item in enumerate(devices):
            if str(item.get("device_id") or "").strip() != str(device_id or "").strip():
                continue
            if bool(item.get("read_only")):
                return None
            next_state = dict(item.get("state") or {})
            next_state.update(dict(desired_state or {}))
            updated = dict(item)
            updated["state"] = next_state
            updated["updated_at"] = _utc_now()
            devices[index] = updated
            payload["devices"] = devices
            payload["updated_at"] = _utc_now()
            self._write_state(payload)
            return updated
        return None

    def _default_state(self) -> dict[str, Any]:
        now = _utc_now()
        return {
            "updated_at": now,
            "devices": [
                {
                    "device_id": "plug_living_room",
                    "device_type": "switch",
                    "protocol": "simulator",
                    "display_name": "Living Room Plug",
                    "capabilities": ["power"],
                    "read_only": False,
                    "state": {"power": "off"},
                    "updated_at": now,
                },
                {
                    "device_id": "sensor_office_climate",
                    "device_type": "sensor",
                    "protocol": "simulator",
                    "display_name": "Office Climate Sensor",
                    "capabilities": ["temperature_c", "humidity_pct"],
                    "read_only": True,
                    "state": {"temperature_c": 27.4, "humidity_pct": 61},
                    "updated_at": now,
                },
            ],
        }

    def _read_state(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_state(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class IoTControlModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        simulator: LocalIoTDeviceSimulator | None = None,
        event_emitter=None,
    ) -> None:
        settings = get_settings()
        self.state_dir = Path(state_dir or settings.state_dir)
        self.outputs_dir = Path(outputs_dir or settings.outputs_dir)
        self.pending_path = self.state_dir / "iot_pending_actions.json"
        self.records_dir = self.outputs_dir / "iot_actions"
        self.simulator = simulator or LocalIoTDeviceSimulator(state_dir=self.state_dir)
        self.event_emitter = event_emitter or emit_event

    def runtime_snapshot(self) -> dict[str, Any]:
        payload = self.simulator.snapshot()
        devices = list(payload.get("devices", []))
        return {
            "updated_at": str(payload.get("updated_at") or _utc_now()),
            "status": "available",
            "available": True,
            "detail": f"simulator devices={len(devices)}",
            "device_count": len(devices),
            "devices": devices,
        }

    def read_device(self, device_id: str) -> dict[str, Any]:
        device = self.simulator.read_device(device_id)
        if device is None:
            return {
                "status": "blocked",
                "detail": f"Unknown IoT device: {device_id}",
                "device_id": str(device_id or ""),
            }
        return {
            "status": "completed",
            "detail": f"Read device {device.get('display_name') or device_id}.",
            "device": device,
        }

    def preview_actuation(
        self,
        *,
        device_id: str,
        desired_state: dict[str, Any],
        session_id: str | None = None,
    ) -> dict[str, Any]:
        device = self.simulator.read_device(device_id)
        if device is None:
            return {
                "status": "blocked",
                "detail": f"Unknown IoT device: {device_id}",
                "device_id": str(device_id or ""),
            }
        if bool(device.get("read_only")):
            return {
                "status": "blocked",
                "detail": f"IoT device {device_id} is read-only.",
                "device_id": str(device_id or ""),
            }
        token = f"iot-{uuid.uuid4().hex[:10]}"
        pending = {
            "updated_at": _utc_now(),
            "confirmation_token": token,
            "session_id": str(session_id or "default"),
            "device_id": str(device_id or ""),
            "desired_state": dict(desired_state or {}),
        }
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        self.pending_path.write_text(json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
        self._emit_progress("iot actuation preview", {"device_id": device_id, "confirmation_token": token})
        return {
            "status": "awaiting_confirmation",
            "detail": f"Confirm IoT action for {device.get('display_name') or device_id}.",
            "device_id": str(device_id or ""),
            "desired_state": dict(desired_state or {}),
            "confirmation_token": token,
        }

    def confirm_actuation(self, *, confirmation_token: str) -> dict[str, Any]:
        pending = self._read_pending()
        token = str(confirmation_token or "").strip()
        if not pending or str(pending.get("confirmation_token") or "").strip() != token:
            return {
                "status": "blocked",
                "detail": "IoT confirmation token is invalid or expired.",
            }
        device_id = str(pending.get("device_id") or "")
        desired_state = dict(pending.get("desired_state") or {})
        updated = self.simulator.actuate_device(device_id, desired_state)
        if updated is None:
            return {
                "status": "failed",
                "detail": f"IoT actuation failed for {device_id}.",
            }
        self._write_record(
            {
                "updated_at": _utc_now(),
                "device_id": device_id,
                "desired_state": desired_state,
                "confirmation_token": token,
                "result": updated,
            }
        )
        try:
            self.pending_path.unlink()
        except OSError:
            pass
        self._emit_progress("iot actuation completed", {"device_id": device_id, "confirmation_token": token})
        return {
            "status": "completed",
            "detail": f"IoT actuation completed for {updated.get('display_name') or device_id}.",
            "device": updated,
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="iot",
            module_version="0.1.0",
            enabled=True,
            owner="iot",
            capabilities=[
                CapabilityDescriptor(
                    name="iot.device_snapshot",
                    risk_class="read_only",
                    timeout_seconds=15,
                    failure_categories=["tool_unavailable"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "available"]},
                    observability_events=["iot.snapshot"],
                ),
                CapabilityDescriptor(
                    name="iot.device_read",
                    risk_class="read_only",
                    timeout_seconds=15,
                    failure_categories=["tool_unavailable", "invalid_request"],
                    input_schema={"type": "object", "required": ["device_id"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    observability_events=["iot.read"],
                ),
                CapabilityDescriptor(
                    name="iot.device_actuate",
                    risk_class="external_side_effect",
                    confirmation_required=True,
                    timeout_seconds=20,
                    failure_categories=["tool_unavailable", "invalid_request", "timeout"],
                    input_schema={"type": "object", "required": ["device_id", "desired_state"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    observability_events=["iot.preview", "iot.actuate"],
                ),
            ],
            health_endpoint="iot.health_snapshot",
            task_types=["iot.device_snapshot", "iot.device_read", "iot.device_actuate"],
            status="available",
            auth_status="not_required",
        )

    def health_snapshot(self) -> HealthSnapshot:
        runtime = self.runtime_snapshot()
        return HealthSnapshot(
            status=str(runtime.get("status") or "unknown"),
            available=bool(runtime.get("available")),
            updated_at=str(runtime.get("updated_at") or None),
            detail=str(runtime.get("detail") or ""),
            counters={"device_count": int(runtime.get("device_count") or 0)},
            evidence={"devices": list(runtime.get("devices") or [])[:4]},
        )

    def _read_pending(self) -> dict[str, Any]:
        if not self.pending_path.exists():
            return {}
        try:
            return json.loads(self.pending_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_record(self, payload: dict[str, Any]) -> Path:
        self.records_dir.mkdir(parents=True, exist_ok=True)
        path = self.records_dir / f"iot_action_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}_{uuid.uuid4().hex[:8]}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def _emit_progress(self, message: str, payload: dict[str, Any]) -> None:
        event_payload = {"step": "IOT_CONTROL", "message": message}
        event_payload.update(payload)
        self.event_emitter("progress", event_payload)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()