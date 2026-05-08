from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol
from urllib.parse import quote

from ecosystem.config import get_settings
from ecosystem.observability.delivery import write_channel_delivery_log
from ecosystem.observability.events import emit_event


class TelegramTransport(Protocol):
    def send_message(
        self,
        *,
        chat_id: str,
        text: str,
        reply_to_message_id: int | None = None,
    ) -> dict[str, Any]: ...


class TelegramFileTransport(Protocol):
    def get_file(self, *, file_id: str) -> dict[str, Any]: ...

    def download_file(self, *, remote_path: str, destination: Path) -> Path: ...


class VoicePipeline(Protocol):
    def snapshot(self) -> dict[str, Any]: ...

    async def transcribe_audio(
        self,
        *,
        provider: str,
        session_id: str,
        chat_id: str,
        message_id: int | None,
        voice_file_id: str,
        audio_path: Path,
        mime_type: str | None = None,
        duration_seconds: int | None = None,
        file_size_bytes: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...


class TelegramBotTransport:
    def __init__(self, *, bot_token: str, api_base_url: str = "https://api.telegram.org") -> None:
        self.bot_token = str(bot_token or "").strip()
        self.api_base_url = str(api_base_url or "https://api.telegram.org").rstrip("/")

    def send_message(
        self,
        *,
        chat_id: str,
        text: str,
        reply_to_message_id: int | None = None,
    ) -> dict[str, Any]:
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is not configured.")
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
        }
        if reply_to_message_id is not None:
            payload["reply_to_message_id"] = int(reply_to_message_id)
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url=f"{self.api_base_url}/bot{self.bot_token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram sendMessage failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Telegram sendMessage failed: {exc.reason}") from exc
        if not bool(response_payload.get("ok")):
            raise RuntimeError(f"Telegram sendMessage rejected payload: {response_payload}")
        return response_payload


class TelegramBotFileTransport:
    def __init__(self, *, bot_token: str, api_base_url: str = "https://api.telegram.org") -> None:
        self.bot_token = str(bot_token or "").strip()
        self.api_base_url = str(api_base_url or "https://api.telegram.org").rstrip("/")

    def get_file(self, *, file_id: str) -> dict[str, Any]:
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is not configured.")
        request = urllib.request.Request(
            url=f"{self.api_base_url}/bot{self.bot_token}/getFile?file_id={quote(str(file_id or ''), safe='')}",
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram getFile failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Telegram getFile failed: {exc.reason}") from exc
        if not bool(response_payload.get("ok")):
            raise RuntimeError(f"Telegram getFile rejected payload: {response_payload}")
        result = response_payload.get("result")
        if not isinstance(result, dict):
            raise RuntimeError("Telegram getFile returned an invalid payload.")
        return result

    def download_file(self, *, remote_path: str, destination: Path) -> Path:
        if not self.bot_token:
            raise RuntimeError("Telegram bot token is not configured.")
        resolved_remote_path = str(remote_path or "").lstrip("/")
        if not resolved_remote_path:
            raise RuntimeError("Telegram file path is missing.")
        request = urllib.request.Request(
            url=f"{self.api_base_url}/file/bot{self.bot_token}/{resolved_remote_path}",
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                content = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Telegram file download failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Telegram file download failed: {exc.reason}") from exc
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)
        return destination


def _parse_chat_allowlist(raw_value: str) -> set[str]:
    items: set[str] = set()
    for chunk in str(raw_value or "").split(","):
        value = str(chunk or "").strip()
        if value:
            items.add(value)
    return items


class TelegramChannelManager:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        bot_token: str | None = None,
        webhook_secret: str | None = None,
        allowed_chat_ids: set[str] | None = None,
        transport: TelegramTransport | None = None,
        file_transport: TelegramFileTransport | None = None,
        voice_pipeline: VoicePipeline | None = None,
        event_emitter: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        if outputs_dir is not None:
            self.outputs_dir = outputs_dir
        elif state_dir is not None and Path(state_dir) != settings.state_dir:
            self.outputs_dir = Path(state_dir) / "outputs"
        else:
            self.outputs_dir = settings.outputs_dir
        self.state_path = self.state_dir / "telegram_channel_state.json"
        self.delivery_logs_dir = self.outputs_dir / "channel_delivery"
        resolved_token = (
            str(bot_token).strip()
            if bot_token is not None
            else str(os.getenv("AUTOBOT_TELEGRAM_BOT_TOKEN", "")).strip()
        )
        resolved_secret = (
            str(webhook_secret).strip()
            if webhook_secret is not None
            else str(os.getenv("AUTOBOT_TELEGRAM_WEBHOOK_SECRET", "")).strip()
        )
        if allowed_chat_ids is not None:
            resolved_allowlist = {str(item).strip() for item in allowed_chat_ids if str(item).strip()}
        elif state_dir is not None and Path(state_dir) != settings.state_dir:
            resolved_allowlist = set()
        else:
            resolved_allowlist = _parse_chat_allowlist(os.getenv("AUTOBOT_TELEGRAM_ALLOWED_CHAT_IDS", ""))
        self.bot_token = resolved_token
        self.webhook_secret = resolved_secret
        self.allowed_chat_ids = resolved_allowlist
        self.transport = transport or (TelegramBotTransport(bot_token=self.bot_token) if self.bot_token else None)
        self.file_transport = file_transport or (TelegramBotFileTransport(bot_token=self.bot_token) if self.bot_token else None)
        self.voice_pipeline = voice_pipeline
        self.event_emitter = event_emitter or emit_event

    def snapshot(self) -> dict[str, Any]:
        state = self._read_state()
        voice_snapshot = (
            self.voice_pipeline.snapshot()
            if self.voice_pipeline is not None
            else {
                "status": "planned",
                "available": False,
                "detail": "voice pipeline is not configured",
                "reply_modes": ["text"],
            }
        )
        if self.bot_token and self.webhook_secret:
            status = "ready"
        elif self.bot_token:
            status = "partial"
        else:
            status = "planned"
        allow_all_chats = not self.allowed_chat_ids
        updated_at = str(state.get("updated_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        detail_parts = [
            f"bot_token={'configured' if self.bot_token else 'missing'}",
            f"webhook_secret={'configured' if self.webhook_secret else 'optional'}",
            f"allowlist={'all' if allow_all_chats else len(self.allowed_chat_ids)}",
            f"voice={voice_snapshot.get('status') or 'planned'}",
            f"last_delivery={state.get('last_delivery_status') or 'none'}",
        ]
        return {
            "updated_at": updated_at,
            "status": status,
            "available": bool(self.bot_token),
            "detail": " | ".join(detail_parts),
            "counters": {
                "allowed_chat_count": len(self.allowed_chat_ids),
                "allow_all_chats": allow_all_chats,
                "last_message_id": int(state.get("last_message_id") or 0),
            },
            "auth_status": "configured" if self.bot_token else "missing",
            "webhook_secret_configured": bool(self.webhook_secret),
            "allow_all_chats": allow_all_chats,
            "voice_pipeline": voice_snapshot,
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
        message = payload.get("message")
        if not isinstance(message, dict):
            return None
        chat = message.get("chat")
        if not isinstance(chat, dict):
            return None
        chat_id = str(chat.get("id") or "").strip()
        if not chat_id:
            return None
        message_id = message.get("message_id")
        voice = message.get("voice") if isinstance(message.get("voice"), dict) else {}
        text = str(message.get("text") or message.get("caption") or "").strip()
        thread_id = message.get("message_thread_id")
        session_id = f"telegram:{chat_id}"
        if thread_id is not None:
            session_id = f"{session_id}:{thread_id}"
        from_user = message.get("from") if isinstance(message.get("from"), dict) else {}
        if text:
            message_kind = "text"
        elif voice:
            message_kind = "voice"
        else:
            message_kind = "unsupported"
        return {
            "provider": "telegram",
            "update_id": payload.get("update_id"),
            "message_id": int(message_id) if isinstance(message_id, int) else None,
            "chat_id": chat_id,
            "chat_type": str(chat.get("type") or "").strip() or None,
            "user_id": str(from_user.get("id") or "").strip() or None,
            "thread_id": str(thread_id) if thread_id is not None else None,
            "session_id": session_id,
            "message_kind": message_kind,
            "text": text,
            "voice_file_id": str(voice.get("file_id") or "").strip() or None,
            "voice_mime_type": str(voice.get("mime_type") or "").strip() or None,
            "voice_duration_seconds": int(voice.get("duration")) if isinstance(voice.get("duration"), int) else None,
            "voice_file_size_bytes": int(voice.get("file_size")) if isinstance(voice.get("file_size"), int) else None,
        }

    def is_chat_allowed(self, chat_id: str) -> bool:
        if not self.allowed_chat_ids:
            return True
        return str(chat_id or "").strip() in self.allowed_chat_ids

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
                "detail": "Telegram update did not contain a supported message payload.",
            }
            self._record_state(result_status="ignored", detail=result["detail"])
            return result
        chat_id = str(normalized.get("chat_id") or "")
        session_id = str(normalized.get("session_id") or "")
        self._emit_progress(
            "telegram webhook received",
            normalized,
            extra={"delivery_status": "pending"},
        )
        if not self.is_chat_allowed(chat_id):
            result = {
                "status": "blocked",
                "detail": "Telegram chat is not in the allowlist for this pilot.",
                "normalized_update": normalized,
            }
            self._record_state(
                normalized=normalized,
                result_status="blocked",
                detail=result["detail"],
            )
            self._emit_error("telegram chat blocked by allowlist", normalized)
            return result
        if normalized.get("message_kind") == "voice":
            return await self._handle_voice_webhook(normalized, turn_runner=turn_runner)
        if normalized.get("message_kind") != "text":
            result = {
                "status": "ignored",
                "detail": "Telegram message type is not supported yet.",
                "normalized_update": normalized,
            }
            self._record_state(
                normalized=normalized,
                result_status="ignored",
                detail=result["detail"],
            )
            return result
        inbound_text = str(normalized.get("text") or "").strip()
        turn_response = await turn_runner(inbound_text, session_id=session_id)
        reply_text = self._extract_reply_text(turn_response)
        delivery = self._deliver_reply(
            chat_id=chat_id,
            text=reply_text,
            reply_to_message_id=normalized.get("message_id"),
            session_id=session_id,
            source_message_id=normalized.get("message_id"),
            source_message_kind=str(normalized.get("message_kind") or "text"),
        )
        result_status = "completed" if delivery.get("status") == "completed" else "pending_delivery"
        result = {
            "status": result_status,
            "detail": "Telegram webhook processed.",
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
            "telegram webhook processed",
            normalized,
            extra={"delivery_status": delivery.get("status"), "result_status": result_status},
        )
        return result

    async def _handle_voice_webhook(
        self,
        normalized: dict[str, Any],
        *,
        turn_runner,
    ) -> dict[str, Any]:
        chat_id = str(normalized.get("chat_id") or "")
        message_id = normalized.get("message_id")
        session_id = str(normalized.get("session_id") or "")
        voice_file_id = str(normalized.get("voice_file_id") or "")
        if not self.voice_pipeline:
            return self._finalize_voice_non_success(
                normalized,
                detail="Telegram voice notes are recognized but the voice pipeline is not enabled yet.",
                voice_status="unsupported",
                result_status="unsupported",
                fallback_text=(
                    "JARVIS da nhan voice note nhung voice pipeline chua duoc bat. "
                    "Hay gui lai bang text trong luc nay."
                ),
            )
        if not voice_file_id:
            return self._finalize_voice_non_success(
                normalized,
                detail="Telegram voice update is missing file metadata.",
                voice_status="failed",
                result_status="failed",
                fallback_text=(
                    "JARVIS da nhan voice note nhung Telegram khong tra du metadata file. "
                    "Hay thu gui lai bang text."
                ),
            )
        if not self.file_transport:
            return self._finalize_voice_non_success(
                normalized,
                detail="Telegram file transport is not configured yet.",
                voice_status="unsupported",
                result_status="unsupported",
                fallback_text=(
                    "JARVIS da nhan voice note nhung Telegram file transport chua san sang. "
                    "Hay gui lai bang text trong luc nay."
                ),
            )
        try:
            download = self._download_voice_attachment(normalized)
        except Exception as exc:
            return self._finalize_voice_non_success(
                normalized,
                detail=f"Telegram voice download failed: {exc}",
                voice_status="failed",
                result_status="fallback_text",
                fallback_text=self._build_voice_failure_reply(str(exc)),
            )
        voice_result = await self.voice_pipeline.transcribe_audio(
            provider="telegram",
            session_id=session_id,
            chat_id=chat_id,
            message_id=message_id if isinstance(message_id, int) else None,
            voice_file_id=voice_file_id,
            audio_path=Path(str(download.get("audio_path") or "")),
            mime_type=str(normalized.get("voice_mime_type") or "").strip() or None,
            duration_seconds=(
                int(normalized.get("voice_duration_seconds"))
                if isinstance(normalized.get("voice_duration_seconds"), int)
                else None
            ),
            file_size_bytes=int(download.get("file_size_bytes") or 0) or None,
            metadata={
                "chat_type": normalized.get("chat_type"),
                "thread_id": normalized.get("thread_id"),
            },
        )
        if str(voice_result.get("status") or "") != "completed":
            return self._finalize_voice_non_success(
                normalized,
                detail=str(voice_result.get("detail") or "Voice transcription failed."),
                voice_status=str(voice_result.get("status") or "failed"),
                result_status="fallback_text",
                fallback_text=self._build_voice_failure_reply(str(voice_result.get("detail") or "")),
                voice_result=voice_result,
                download=download,
            )
        transcript = str(voice_result.get("transcript") or "").strip()
        if not transcript:
            return self._finalize_voice_non_success(
                normalized,
                detail="Voice transcription returned empty text.",
                voice_status="failed",
                result_status="fallback_text",
                fallback_text=self._build_voice_failure_reply("transcript_empty"),
                voice_result=voice_result,
                download=download,
            )
        turn_response = await turn_runner(transcript, session_id=session_id)
        reply_text = self._extract_reply_text(turn_response)
        delivery = self._deliver_reply(
            chat_id=chat_id,
            text=reply_text,
            reply_to_message_id=message_id if isinstance(message_id, int) else None,
            session_id=session_id,
            source_message_id=message_id if isinstance(message_id, int) else None,
            source_message_kind=str(normalized.get("message_kind") or "voice"),
        )
        result_status = "completed" if delivery.get("status") == "completed" else "pending_delivery"
        result = {
            "status": result_status,
            "detail": "Telegram voice note processed.",
            "normalized_update": normalized,
            "download": download,
            "voice_pipeline": voice_result,
            "turn_response": turn_response,
            "delivery": delivery,
        }
        self._record_state(
            normalized=normalized,
            result_status=result_status,
            detail=result["detail"],
            delivery_status=str(delivery.get("status") or "").strip() or None,
            voice_status=str(voice_result.get("status") or "").strip() or None,
            transcript_excerpt=transcript[:240],
            transcript_record_path=str(voice_result.get("transcript_record_path") or "").strip() or None,
            delivery_log_path=str(delivery.get("log_path") or "").strip() or None,
        )
        self._emit_progress(
            "telegram voice webhook processed",
            normalized,
            extra={"delivery_status": delivery.get("status"), "result_status": result_status},
        )
        return result

    def _deliver_reply(
        self,
        *,
        chat_id: str,
        text: str,
        reply_to_message_id: int | None,
        session_id: str | None = None,
        source_message_id: int | None = None,
        source_message_kind: str = "text",
    ) -> dict[str, Any]:
        preview = {
            "chat_id": chat_id,
            "text": text,
            "reply_to_message_id": reply_to_message_id,
        }
        if self.transport is None:
            record, path = write_channel_delivery_log(
                delivery_logs_dir=self.delivery_logs_dir,
                provider="telegram",
                session_id=session_id,
                target_type="chat_id",
                target_id=chat_id,
                delivery_status="not_configured",
                detail="Telegram outbound transport is not configured yet.",
                preview=preview,
                reply_to_message_id=reply_to_message_id,
                source_message_id=source_message_id,
                metadata={"source_message_kind": source_message_kind},
            )
            return {
                "status": "not_configured",
                "detail": "Telegram outbound transport is not configured yet.",
                "preview": preview,
                "log_id": record["log_id"],
                "log_path": str(path),
            }
        try:
            response = self.transport.send_message(
                chat_id=chat_id,
                text=text,
                reply_to_message_id=reply_to_message_id,
            )
        except Exception as exc:
            self._emit_error(
                "telegram delivery failed",
                {"provider": "telegram", "chat_id": chat_id},
                extra={"error": str(exc)},
            )
            record, path = write_channel_delivery_log(
                delivery_logs_dir=self.delivery_logs_dir,
                provider="telegram",
                session_id=session_id,
                target_type="chat_id",
                target_id=chat_id,
                delivery_status="failed",
                detail=str(exc),
                preview=preview,
                reply_to_message_id=reply_to_message_id,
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
            provider="telegram",
            session_id=session_id,
            target_type="chat_id",
            target_id=chat_id,
            delivery_status="completed",
            detail="Telegram reply sent.",
            preview=preview,
            provider_response=response,
            reply_to_message_id=reply_to_message_id,
            source_message_id=source_message_id,
            metadata={"source_message_kind": source_message_kind},
        )
        return {
            "status": "completed",
            "detail": "Telegram reply sent.",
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

    def _download_voice_attachment(self, normalized: dict[str, Any]) -> dict[str, Any]:
        if self.file_transport is None:
            raise RuntimeError("Telegram file transport is not configured.")
        voice_file_id = str(normalized.get("voice_file_id") or "").strip()
        if not voice_file_id:
            raise RuntimeError("Telegram voice file id is missing.")
        file_meta = self.file_transport.get_file(file_id=voice_file_id)
        remote_path = str(file_meta.get("file_path") or "").strip()
        if not remote_path:
            raise RuntimeError("Telegram getFile did not return file_path.")
        suffix = Path(remote_path).suffix or ".ogg"
        chat_id = str(normalized.get("chat_id") or "chat").strip() or "chat"
        message_id = normalized.get("message_id")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = (
            self.settings.tmp_dir
            / "voice"
            / "telegram"
            / f"{chat_id}_{message_id if isinstance(message_id, int) else 'voice'}_{stamp}{suffix}"
        )
        audio_path = self.file_transport.download_file(remote_path=remote_path, destination=destination)
        return {
            "status": "completed",
            "detail": "Telegram voice attachment downloaded.",
            "audio_path": str(audio_path),
            "remote_path": remote_path,
            "file_size_bytes": int(file_meta.get("file_size") or 0) or normalized.get("voice_file_size_bytes"),
        }

    def _finalize_voice_non_success(
        self,
        normalized: dict[str, Any],
        *,
        detail: str,
        voice_status: str,
        result_status: str,
        fallback_text: str,
        voice_result: dict[str, Any] | None = None,
        download: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        reply_to_message_id = normalized.get("message_id")
        delivery = self._deliver_reply(
            chat_id=str(normalized.get("chat_id") or ""),
            text=fallback_text,
            reply_to_message_id=reply_to_message_id if isinstance(reply_to_message_id, int) else None,
            session_id=str(normalized.get("session_id") or "").strip() or None,
            source_message_id=reply_to_message_id if isinstance(reply_to_message_id, int) else None,
            source_message_kind=str(normalized.get("message_kind") or "voice"),
        )
        effective_status = result_status
        if result_status == "fallback_text" and delivery.get("status") != "completed":
            effective_status = "failed"
        result = {
            "status": effective_status,
            "detail": detail,
            "normalized_update": normalized,
            "download": download or {},
            "voice_pipeline": voice_result or {"status": voice_status, "detail": detail},
            "delivery": delivery,
        }
        self._record_state(
            normalized=normalized,
            result_status=effective_status,
            detail=detail,
            delivery_status=str(delivery.get("status") or "").strip() or None,
            voice_status=voice_status,
            transcript_excerpt=str((voice_result or {}).get("transcript") or "")[:240],
            transcript_record_path=str((voice_result or {}).get("transcript_record_path") or "").strip() or None,
            delivery_log_path=str(delivery.get("log_path") or "").strip() or None,
        )
        return result

    def _build_voice_failure_reply(self, detail: str) -> str:
        compact_detail = " ".join(str(detail or "").strip().split())[:160]
        if compact_detail:
            return (
                "JARVIS da nhan voice note nhung chua chuyen giong noi thanh van ban duoc. "
                f"Hay thu gui lai bang text. Chi tiet: {compact_detail}"
            )
        return (
            "JARVIS da nhan voice note nhung chua chuyen giong noi thanh van ban duoc. "
            "Hay thu gui lai bang text."
        )

    def _record_state(
        self,
        *,
        normalized: dict[str, Any] | None = None,
        result_status: str,
        detail: str,
        delivery_status: str | None = None,
        delivery_log_path: str | None = None,
        voice_status: str | None = None,
        transcript_excerpt: str | None = None,
        transcript_record_path: str | None = None,
    ) -> None:
        state = self._read_state()
        updated_at = datetime.now(timezone.utc).isoformat()
        if normalized:
            state.update(
                {
                    "last_update_id": normalized.get("update_id"),
                    "last_chat_id": normalized.get("chat_id"),
                    "last_session_id": normalized.get("session_id"),
                    "last_message_id": normalized.get("message_id"),
                    "last_message_kind": normalized.get("message_kind"),
                }
            )
        state["updated_at"] = updated_at
        state["last_result_status"] = result_status
        state["last_detail"] = detail
        if delivery_status:
            state["last_delivery_status"] = delivery_status
        if delivery_log_path:
            state["last_delivery_log_path"] = delivery_log_path
        if voice_status:
            state["last_voice_status"] = voice_status
        if transcript_excerpt is not None:
            state["last_voice_transcript_excerpt"] = transcript_excerpt
        if transcript_record_path:
            state["last_voice_transcript_record_path"] = transcript_record_path
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _emit_progress(self, message: str, normalized: dict[str, Any], *, extra: dict[str, Any] | None = None) -> None:
        payload = {
            "step": "CHANNEL_GATEWAY_TELEGRAM",
            "message": message,
            "provider": "telegram",
            "chat_id": normalized.get("chat_id"),
            "session_id": normalized.get("session_id"),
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
            "step": "CHANNEL_GATEWAY_TELEGRAM",
            "message": message,
            "provider": "telegram",
            "chat_id": normalized.get("chat_id"),
            "session_id": normalized.get("session_id"),
        }
        if extra:
            payload.update(extra)
        self.event_emitter("error", payload)
