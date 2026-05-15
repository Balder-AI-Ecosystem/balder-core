from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

from ecosystem.config import get_settings
from ecosystem.observability.delivery import write_channel_delivery_log
from ecosystem.observability.events import emit_event


class ZaloTransport(Protocol):
    def send_message(
        self,
        *,
        user_id: str,
        text: str,
    ) -> dict[str, Any]: ...


class ZaloBotTransport:
    def __init__(
        self,
        *,
        access_token: str,
        api_base_url: str = "https://openapi.zalo.me/v3.0/oa/message/cs",
    ) -> None:
        self.access_token = str(access_token or "").strip()
        self.api_base_url = str(api_base_url or "https://openapi.zalo.me/v3.0/oa/message/cs").rstrip("/")

    def send_message(
        self,
        *,
        user_id: str,
        text: str,
    ) -> dict[str, Any]:
        if not self.access_token:
            raise RuntimeError("Zalo OA access token is not configured.")
        payload = {
            "recipient": {"user_id": str(user_id or "").strip()},
            "message": {"text": str(text or "").strip()},
        }
        request = urllib.request.Request(
            url=self.api_base_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "access_token": self.access_token,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Zalo send message failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Zalo send message failed: {exc.reason}") from exc
        return response_payload


def _parse_allowlist(raw_value: str) -> set[str]:
    items: set[str] = set()
    for chunk in str(raw_value or "").split(","):
        value = str(chunk or "").strip()
        if value:
            items.add(value)
    return items


class ZaloChannelManager:
    def __init__(
        self,
        *,
        state_dir: Path,
        outputs_dir: Path | None = None,
        access_token: str | None = None,
        webhook_secret: str | None = None,
        allowed_user_ids: set[str] | None = None,
        transport: ZaloTransport | None = None,
        event_emitter: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        settings = get_settings()
        resolved_token = (
            str(access_token).strip()
            if access_token is not None
            else str(os.getenv("AUTOBOT_ZALO_OA_ACCESS_TOKEN", "")).strip()
        )
        resolved_secret = (
            str(webhook_secret).strip()
            if webhook_secret is not None
            else str(os.getenv("AUTOBOT_ZALO_WEBHOOK_SECRET", "")).strip()
        )
        resolved_allowlist = (
            {str(item).strip() for item in allowed_user_ids if str(item).strip()}
            if allowed_user_ids is not None
            else _parse_allowlist(os.getenv("AUTOBOT_ZALO_ALLOWED_USER_IDS", ""))
        )
        self.state_dir = state_dir
        if outputs_dir is not None:
            self.outputs_dir = outputs_dir
        elif Path(state_dir) != settings.state_dir:
            self.outputs_dir = Path(state_dir) / "outputs"
        else:
            self.outputs_dir = settings.outputs_dir
        self.state_path = self.state_dir / "zalo_channel_state.json"
        self.delivery_logs_dir = self.outputs_dir / "channel_delivery"
        self.access_token = resolved_token
        self.webhook_secret = resolved_secret
        self.allowed_user_ids = resolved_allowlist
        self.transport = transport or (ZaloBotTransport(access_token=self.access_token) if self.access_token else None)
        self.event_emitter = event_emitter or emit_event

    def snapshot(self) -> dict[str, Any]:
        state = self._read_state()
        if self.access_token and self.webhook_secret:
            status = "ready"
        elif self.access_token:
            status = "partial"
        else:
            status = "planned"
        allow_all_users = not self.allowed_user_ids
        updated_at = str(state.get("updated_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        detail_parts = [
            f"oa_access_token={'configured' if self.access_token else 'missing'}",
            f"webhook_secret={'configured' if self.webhook_secret else 'optional'}",
            f"allowlist={'all' if allow_all_users else len(self.allowed_user_ids)}",
            f"last_delivery={state.get('last_delivery_status') or 'none'}",
        ]
        return {
            "updated_at": updated_at,
            "status": status,
            "available": bool(self.access_token),
            "detail": " | ".join(detail_parts),
            "counters": {
                "allowed_user_count": len(self.allowed_user_ids),
                "allow_all_users": allow_all_users,
            },
            "auth_status": "configured" if self.access_token else "missing",
            "webhook_secret_configured": bool(self.webhook_secret),
            "allow_all_users": allow_all_users,
            "last_update": state,
        }

    def verify_webhook_secret(self, provided_secret: str | None) -> bool:
        expected_secret = str(self.webhook_secret or "").strip()
        if not expected_secret:
            return True
        return str(provided_secret or "").strip() == expected_secret

    def normalize_update(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(payload, dict):
            return None
        raw_payload = dict(payload)
        data = raw_payload.get("data")
        if isinstance(data, dict):
            raw_payload = data
        sender = raw_payload.get("sender") if isinstance(raw_payload.get("sender"), dict) else {}
        message = raw_payload.get("message") if isinstance(raw_payload.get("message"), dict) else {}
        user_id = (
            str(sender.get("id") or raw_payload.get("user_id") or raw_payload.get("sender_id") or "").strip()
        )
        if not user_id:
            return None
        text = str(message.get("text") or raw_payload.get("text") or "").strip()
        conversation_id = str(
            raw_payload.get("conversation_id")
            or message.get("conversation_id")
            or raw_payload.get("thread_id")
            or ""
        ).strip()
        session_id = f"zalo:{user_id}"
        if conversation_id:
            session_id = f"{session_id}:{conversation_id}"
        message_id = str(message.get("msg_id") or message.get("message_id") or raw_payload.get("message_id") or "").strip()
        return {
            "provider": "zalo",
            "event_name": str(payload.get("event_name") or raw_payload.get("event_name") or "message").strip(),
            "user_id": user_id,
            "session_id": session_id,
            "conversation_id": conversation_id or None,
            "message_id": message_id or None,
            "message_kind": "text" if text else "unsupported",
            "text": text,
        }

    def is_user_allowed(self, user_id: str) -> bool:
        if not self.allowed_user_ids:
            return True
        return str(user_id or "").strip() in self.allowed_user_ids

    async def handle_webhook(
        self,
        payload: dict[str, Any],
        *,
        turn_runner,
    ) -> dict[str, Any]:
        normalized = self.normalize_update(payload)
        if normalized is None:
            result = {
                "status": "ignored",
                "detail": "Zalo update did not contain a supported message payload.",
            }
            self._record_state(result_status="ignored", detail=result["detail"])
            return result
        user_id = str(normalized.get("user_id") or "")
        session_id = str(normalized.get("session_id") or "")
        self._emit_progress(
            "zalo webhook received",
            normalized,
            extra={"delivery_status": "pending"},
        )
        if not self.is_user_allowed(user_id):
            result = {
                "status": "blocked",
                "detail": "Zalo user is not in the allowlist for this pilot.",
                "normalized_update": normalized,
            }
            self._record_state(normalized=normalized, result_status="blocked", detail=result["detail"])
            self._emit_error("zalo user blocked by allowlist", normalized)
            return result
        if normalized.get("message_kind") != "text":
            result = {
                "status": "ignored",
                "detail": "Zalo message type is not supported yet.",
                "normalized_update": normalized,
            }
            self._record_state(normalized=normalized, result_status="ignored", detail=result["detail"])
            return result
        inbound_text = str(normalized.get("text") or "").strip()
        turn_response = await turn_runner(inbound_text, session_id=session_id)
        reply_text = self._extract_reply_text(turn_response)
        delivery = self._deliver_reply(
            user_id=user_id,
            text=reply_text,
            session_id=session_id,
            source_message_id=normalized.get("message_id"),
            source_message_kind=str(normalized.get("message_kind") or "text"),
        )
        result_status = "completed" if delivery.get("status") == "completed" else "pending_delivery"
        result = {
            "status": result_status,
            "detail": "Zalo webhook processed.",
            "normalized_update": normalized,
            "turn_response": turn_response,
            "delivery": delivery,
        }
        self._record_state(
            normalized=normalized,
            result_status=result_status,
            detail=result["detail"],
            delivery_status=str(delivery.get("status") or "").strip() or None,
            delivery_log_path=str(delivery.get("log_path") or "").strip() or None,
        )
        self._emit_progress(
            "zalo webhook processed",
            normalized,
            extra={"delivery_status": delivery.get("status"), "result_status": result_status},
        )
        return result

    def _deliver_reply(
        self,
        *,
        user_id: str,
        text: str,
        session_id: str | None = None,
        source_message_id: str | None = None,
        source_message_kind: str = "text",
    ) -> dict[str, Any]:
        preview = {
            "user_id": user_id,
            "text": text,
        }
        if self.transport is None:
            record, path = write_channel_delivery_log(
                delivery_logs_dir=self.delivery_logs_dir,
                provider="zalo",
                session_id=session_id,
                target_type="user_id",
                target_id=user_id,
                delivery_status="not_configured",
                detail="Zalo outbound transport is not configured yet.",
                preview=preview,
                source_message_id=source_message_id,
                metadata={"source_message_kind": source_message_kind},
            )
            return {
                "status": "not_configured",
                "detail": "Zalo outbound transport is not configured yet.",
                "preview": preview,
                "log_id": record["log_id"],
                "log_path": str(path),
            }
        try:
            response = self.transport.send_message(user_id=user_id, text=text)
        except Exception as exc:
            self._emit_error(
                "zalo delivery failed",
                {"provider": "zalo", "user_id": user_id},
                extra={"error": str(exc)},
            )
            record, path = write_channel_delivery_log(
                delivery_logs_dir=self.delivery_logs_dir,
                provider="zalo",
                session_id=session_id,
                target_type="user_id",
                target_id=user_id,
                delivery_status="failed",
                detail=str(exc),
                preview=preview,
                source_message_id=source_message_id,
                metadata={"source_message_kind": source_message_kind},
            )
            return {
                "status": "failed",
                "detail": str(exc),
                "preview": preview,
                "log_id": record["log_id"],
                "log_path": str(path),
            }
        record, path = write_channel_delivery_log(
            delivery_logs_dir=self.delivery_logs_dir,
            provider="zalo",
            session_id=session_id,
            target_type="user_id",
            target_id=user_id,
            delivery_status="completed",
            detail="Zalo reply sent.",
            preview=preview,
            provider_response=response,
            source_message_id=source_message_id,
            metadata={"source_message_kind": source_message_kind},
        )
        return {
            "status": "completed",
            "detail": "Zalo reply sent.",
            "preview": preview,
            "provider_response": response,
            "provider_message_id": record.get("provider_message_id"),
            "log_id": record["log_id"],
            "log_path": str(path),
        }

    def _extract_reply_text(self, turn_response: Any) -> str:
        if isinstance(turn_response, str):
            value = turn_response.strip()
            return value or "JARVIS da nhan tin nhan nhung chua co noi dung phan hoi."
        if isinstance(turn_response, dict):
            for key in ("content", "reply", "detail", "message"):
                value = str(turn_response.get(key) or "").strip()
                if value:
                    return value
            return json.dumps(turn_response, ensure_ascii=False)
        return str(turn_response or "").strip() or "JARVIS da nhan tin nhan nhung chua co noi dung phan hoi."

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _record_state(
        self,
        *,
        normalized: dict[str, Any] | None = None,
        result_status: str,
        detail: str,
        delivery_status: str | None = None,
        delivery_log_path: str | None = None,
    ) -> None:
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "last_result_status": result_status,
            "last_delivery_status": delivery_status,
            "detail": str(detail or "").strip(),
        }
        if delivery_log_path:
            payload["last_delivery_log_path"] = delivery_log_path
        if normalized:
            payload.update(
                {
                    "provider": normalized.get("provider"),
                    "session_id": normalized.get("session_id"),
                    "user_id": normalized.get("user_id"),
                    "message_id": normalized.get("message_id"),
                    "message_kind": normalized.get("message_kind"),
                    "text_excerpt": str(normalized.get("text") or "").strip()[:240],
                }
            )
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _emit_progress(
        self,
        message: str,
        normalized: dict[str, Any],
        *,
        extra: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            "step": "CHANNEL_GATEWAY_ZALO",
            "message": message,
            "provider": normalized.get("provider"),
            "session_id": normalized.get("session_id"),
            "user_id": normalized.get("user_id"),
            "message_kind": normalized.get("message_kind"),
        }
        if extra:
            payload.update(extra)
        self.event_emitter("progress", payload)

    def _emit_error(
        self,
        message: str,
        normalized: dict[str, Any],
        *,
        extra: dict[str, Any] | None = None,
    ) -> None:
        payload = {
            "step": "CHANNEL_GATEWAY_ZALO",
            "message": message,
            "provider": normalized.get("provider"),
            "session_id": normalized.get("session_id"),
            "user_id": normalized.get("user_id"),
        }
        if extra:
            payload.update(extra)
        self.event_emitter("error", payload)
