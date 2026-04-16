from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def write_channel_delivery_log(
    *,
    delivery_logs_dir: Path,
    provider: str,
    session_id: str | None,
    target_type: str,
    target_id: str,
    delivery_status: str,
    detail: str,
    preview: dict[str, Any],
    provider_response: dict[str, Any] | None = None,
    message_kind: str = "text",
    reply_to_message_id: str | int | None = None,
    source_message_id: str | int | None = None,
    metadata: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], Path]:
    recorded_at = datetime.now(timezone.utc).isoformat()
    provider_token = str(provider or "channel").strip() or "channel"
    log_id = f"{provider_token}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    response_payload = dict(provider_response or {})
    record = {
        "log_id": log_id,
        "recorded_at": recorded_at,
        "provider": provider_token,
        "direction": "outbound",
        "message_kind": str(message_kind or "text").strip() or "text",
        "session_id": str(session_id or "").strip() or None,
        "channel_target": {
            "type": str(target_type or "").strip() or "target",
            "id": str(target_id or "").strip() or None,
        },
        "delivery_status": str(delivery_status or "unknown").strip() or "unknown",
        "detail": str(detail or "").strip(),
        "preview": dict(preview or {}),
        "provider_message_id": _provider_message_id(provider_token, response_payload),
        "provider_response": response_payload,
        "message_refs": {
            "source_message_id": str(source_message_id).strip() if source_message_id is not None else None,
            "reply_to_message_id": str(reply_to_message_id).strip() if reply_to_message_id is not None else None,
        },
        "metadata": dict(metadata or {}),
    }
    delivery_logs_dir.mkdir(parents=True, exist_ok=True)
    path = delivery_logs_dir / f"{log_id}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record, path


def _provider_message_id(provider: str, response_payload: dict[str, Any]) -> str | None:
    if provider == "telegram":
        result = response_payload.get("result")
        if isinstance(result, dict):
            message_id = result.get("message_id")
            if message_id is not None:
                return str(message_id).strip() or None
    if provider == "zalo":
        data = response_payload.get("data")
        if isinstance(data, dict):
            message_id = data.get("message_id")
            if message_id is not None:
                return str(message_id).strip() or None
    message_id = response_payload.get("message_id")
    if message_id is not None:
        return str(message_id).strip() or None
    return None
