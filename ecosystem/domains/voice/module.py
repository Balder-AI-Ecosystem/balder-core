from __future__ import annotations

import json
import mimetypes
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import httpx

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.observability.events import emit_event


class SpeechToTextClient(Protocol):
    def configured(self) -> bool: ...

    async def transcribe(
        self,
        *,
        audio_path: Path,
        mime_type: str | None = None,
        language: str | None = None,
        prompt: str | None = None,
    ) -> dict[str, Any]: ...


class TextToSpeechClient(Protocol):
    def configured(self) -> bool: ...


class OpenAICompatibleSpeechToTextClient:
    def __init__(
        self,
        *,
        url: str | None = None,
        model: str | None = None,
        token: str | None = None,
        timeout_seconds: int | None = None,
        language: str | None = None,
        prompt: str | None = None,
    ) -> None:
        self.url = str(url if url is not None else os.getenv("AUTOBOT_VOICE_STT_URL", "")).strip()
        self.model = str(
            model if model is not None else os.getenv("AUTOBOT_VOICE_STT_MODEL", "gpt-4o-mini-transcribe")
        ).strip()
        self.token = str(token if token is not None else os.getenv("AUTOBOT_VOICE_STT_TOKEN", "")).strip()
        timeout_raw = timeout_seconds if timeout_seconds is not None else os.getenv("AUTOBOT_VOICE_STT_TIMEOUT_SECONDS", "45")
        self.timeout_seconds = max(int(timeout_raw or 45), 10)
        self.language = str(language if language is not None else os.getenv("AUTOBOT_VOICE_STT_LANGUAGE", "")).strip() or None
        self.prompt = str(prompt if prompt is not None else os.getenv("AUTOBOT_VOICE_STT_PROMPT", "")).strip() or None

    def configured(self) -> bool:
        return bool(self.url and self.model)

    async def transcribe(
        self,
        *,
        audio_path: Path,
        mime_type: str | None = None,
        language: str | None = None,
        prompt: str | None = None,
    ) -> dict[str, Any]:
        if not self.configured():
            raise RuntimeError("Speech-to-text provider is not configured.")
        if not audio_path.exists():
            raise RuntimeError(f"Audio file does not exist: {audio_path}")
        resolved_mime_type = (
            str(mime_type or "").strip()
            or mimetypes.guess_type(audio_path.name)[0]
            or "application/octet-stream"
        )
        data: dict[str, Any] = {"model": self.model}
        resolved_language = str(language or self.language or "").strip()
        resolved_prompt = str(prompt or self.prompt or "").strip()
        if resolved_language:
            data["language"] = resolved_language
        if resolved_prompt:
            data["prompt"] = resolved_prompt
        headers: dict[str, str] = {}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            with audio_path.open("rb") as handle:
                response = await client.post(
                    self.url,
                    headers=headers,
                    data=data,
                    files={"file": (audio_path.name, handle, resolved_mime_type)},
                )
            response.raise_for_status()
            try:
                payload = response.json()
            except ValueError as exc:
                raise RuntimeError("Speech-to-text provider returned non-JSON payload.") from exc

        transcript = self._extract_text(payload)
        if not transcript:
            raise RuntimeError("Speech-to-text provider returned an empty transcript.")
        return {
            "text": transcript,
            "model": self.model,
            "provider": "openai_compatible_http",
            "response_keys": sorted(payload.keys()) if isinstance(payload, dict) else [],
        }

    @staticmethod
    def _extract_text(payload: Any) -> str:
        if isinstance(payload, dict):
            direct = str(payload.get("text") or payload.get("transcript") or "").strip()
            if direct:
                return direct
            data = payload.get("data")
            if isinstance(data, dict):
                nested = str(data.get("text") or data.get("transcript") or "").strip()
                if nested:
                    return nested
        return ""


class OpenAICompatibleTextToSpeechClient:
    def __init__(
        self,
        *,
        url: str | None = None,
        model: str | None = None,
        token: str | None = None,
    ) -> None:
        self.url = str(url if url is not None else os.getenv("AUTOBOT_VOICE_TTS_URL", "")).strip()
        self.model = str(model if model is not None else os.getenv("AUTOBOT_VOICE_TTS_MODEL", "gpt-4o-mini-tts")).strip()
        self.token = str(token if token is not None else os.getenv("AUTOBOT_VOICE_TTS_TOKEN", "")).strip()

    def configured(self) -> bool:
        return bool(self.url and self.model)


class VoicePipelineModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        stt_client: SpeechToTextClient | None = None,
        tts_client: TextToSpeechClient | None = None,
        event_emitter=None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.state_path = self.state_dir / "voice_pipeline_state.json"
        self.records_dir = self.outputs_dir / "voice_transcripts"
        self.stt_client = stt_client or OpenAICompatibleSpeechToTextClient()
        self.tts_client = tts_client or OpenAICompatibleTextToSpeechClient()
        self.event_emitter = event_emitter or emit_event

    def snapshot(self) -> dict[str, Any]:
        state = self._read_state()
        stt_configured = bool(self.stt_client and self.stt_client.configured())
        tts_configured = bool(self.tts_client and self.tts_client.configured())
        if stt_configured:
            status = "ready"
        elif tts_configured:
            status = "partial"
        else:
            status = "planned"
        updated_at = str(state.get("updated_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        reply_modes = ["text"]
        if tts_configured:
            reply_modes.append("voice")
        return {
            "updated_at": updated_at,
            "status": status,
            "available": stt_configured,
            "detail": (
                f"stt={'configured' if stt_configured else 'missing'}"
                f" | tts={'configured' if tts_configured else 'optional'}"
                f" | last_transcription={state.get('last_status') or 'none'}"
            ),
            "reply_modes": reply_modes,
            "stt_configured": stt_configured,
            "tts_configured": tts_configured,
            "counters": {
                "transcription_count": int(state.get("transcription_count") or 0),
                "failure_count": int(state.get("failure_count") or 0),
            },
            "last_transcription": state,
        }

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
    ) -> dict[str, Any]:
        transcript_id = self._build_transcript_id(provider=provider, session_id=session_id)
        payload_base = {
            "transcript_id": transcript_id,
            "provider": provider,
            "session_id": session_id,
            "chat_id": chat_id,
            "message_id": message_id,
            "voice_file_id": voice_file_id,
            "audio_path": str(audio_path),
            "mime_type": mime_type,
            "duration_seconds": duration_seconds,
            "file_size_bytes": file_size_bytes,
            "metadata": metadata or {},
        }
        self._emit_progress(
            "voice transcription started",
            {
                "provider": provider,
                "session_id": session_id,
                "chat_id": chat_id,
                "message_id": message_id,
                "transcript_id": transcript_id,
            },
        )
        if not audio_path.exists():
            return self._record_result(
                {
                    **payload_base,
                    "status": "failed",
                    "detail": f"Audio file does not exist: {audio_path}",
                    "transcript": "",
                    "engine": {},
                }
            )
        if not self.stt_client or not self.stt_client.configured():
            return self._record_result(
                {
                    **payload_base,
                    "status": "unsupported",
                    "detail": "Speech-to-text provider is not configured.",
                    "transcript": "",
                    "engine": {},
                }
            )
        try:
            stt_payload = await self.stt_client.transcribe(
                audio_path=audio_path,
                mime_type=mime_type,
            )
            transcript = str(stt_payload.get("text") or "").strip()
            if not transcript:
                raise RuntimeError("Speech-to-text provider returned an empty transcript.")
            return self._record_result(
                {
                    **payload_base,
                    "status": "completed",
                    "detail": "Voice note transcribed.",
                    "transcript": transcript,
                    "engine": {
                        "provider": str(stt_payload.get("provider") or ""),
                        "model": str(stt_payload.get("model") or ""),
                        "response_keys": list(stt_payload.get("response_keys") or []),
                    },
                }
            )
        except Exception as exc:
            return self._record_result(
                {
                    **payload_base,
                    "status": "failed",
                    "detail": str(exc).strip() or exc.__class__.__name__,
                    "transcript": "",
                    "engine": {},
                }
            )

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="voice_pipeline",
            module_version="0.1.0",
            enabled=True,
            owner="voice",
            capabilities=[
                CapabilityDescriptor(
                    name="voice_pipeline.speech_to_text",
                    risk_class="external_side_effect",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=90,
                    failure_categories=["external_service", "timeout", "tool_unavailable", "invalid_request"],
                    input_schema={"type": "object", "required": ["provider", "session_id", "audio_path"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["voice_pipeline.transcription"],
                ),
                CapabilityDescriptor(
                    name="voice_pipeline.text_to_speech",
                    risk_class="external_side_effect",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=90,
                    failure_categories=["external_service", "timeout", "tool_unavailable"],
                    input_schema={"type": "object", "required": ["text"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["voice_pipeline.tts"],
                ),
            ],
            health_endpoint="voice_pipeline.health_snapshot",
            task_types=[
                "voice_pipeline.speech_to_text",
                "voice_pipeline.text_to_speech",
            ],
            status="available",
            auth_status="partial",
        )

    def health_snapshot(self) -> HealthSnapshot:
        runtime = self.snapshot()
        return HealthSnapshot(
            status=str(runtime.get("status") or "unknown"),
            available=bool(runtime.get("available")),
            updated_at=str(runtime.get("updated_at") or None),
            detail=str(runtime.get("detail") or ""),
            counters=dict(runtime.get("counters") or {}),
            evidence={"last_transcription": runtime.get("last_transcription") or {}},
        )

    def _record_result(self, payload: dict[str, Any]) -> dict[str, Any]:
        updated_at = datetime.now(timezone.utc).isoformat()
        payload["updated_at"] = updated_at
        record_path = self._write_record(payload)
        state = self._read_state()
        status = str(payload.get("status") or "unknown")
        if status == "completed":
            state["transcription_count"] = int(state.get("transcription_count") or 0) + 1
        elif status in {"failed", "unsupported"}:
            state["failure_count"] = int(state.get("failure_count") or 0) + 1
        state.update(
            {
                "updated_at": updated_at,
                "last_status": status,
                "last_detail": str(payload.get("detail") or ""),
                "last_transcript_id": payload.get("transcript_id"),
                "last_session_id": payload.get("session_id"),
                "last_provider": payload.get("provider"),
                "last_message_id": payload.get("message_id"),
                "last_voice_file_id": payload.get("voice_file_id"),
                "last_record_path": str(record_path),
                "last_transcript_excerpt": str(payload.get("transcript") or "")[:240],
            }
        )
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        self._emit_progress(
            "voice transcription completed" if status == "completed" else "voice transcription not completed",
            {
                "provider": payload.get("provider"),
                "session_id": payload.get("session_id"),
                "chat_id": payload.get("chat_id"),
                "message_id": payload.get("message_id"),
                "status": status,
                "transcript_id": payload.get("transcript_id"),
            },
        )
        return {
            "status": status,
            "detail": str(payload.get("detail") or ""),
            "transcript": str(payload.get("transcript") or ""),
            "transcript_id": str(payload.get("transcript_id") or ""),
            "transcript_record_path": str(record_path),
            "engine": dict(payload.get("engine") or {}),
            "reply_modes": ["text", "voice"] if self.tts_client and self.tts_client.configured() else ["text"],
        }

    def _write_record(self, payload: dict[str, Any]) -> Path:
        self.records_dir.mkdir(parents=True, exist_ok=True)
        record_path = self.records_dir / f"{payload['transcript_id']}.json"
        record_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return record_path

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _emit_progress(self, message: str, payload: dict[str, Any]) -> None:
        event_payload = {
            "step": "VOICE_PIPELINE",
            "message": message,
        }
        event_payload.update(payload)
        self.event_emitter("progress", event_payload)

    @staticmethod
    def _build_transcript_id(*, provider: str, session_id: str) -> str:
        safe_provider = "".join(ch for ch in str(provider or "voice") if ch.isalnum() or ch in {"_", "-"}).strip("_-") or "voice"
        safe_session = "".join(ch for ch in str(session_id or "session") if ch.isalnum() or ch in {"_", "-", ":"})
        safe_session = safe_session.replace(":", "_")[:48].strip("_-") or "session"
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return f"{safe_provider}_{safe_session}_{stamp}_{uuid.uuid4().hex[:8]}"
