from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.domains.channels.telegram import TelegramChannelManager
from ecosystem.domains.channels.zalo import ZaloChannelManager
from ecosystem.domains.voice import VoicePipelineModule


class ChannelGatewayModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        telegram_manager: TelegramChannelManager | None = None,
        zalo_manager: ZaloChannelManager | None = None,
        voice_pipeline: VoicePipelineModule | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self._telegram_manager = telegram_manager
        self._zalo_manager = zalo_manager
        self._voice_pipeline = voice_pipeline

    @property
    def voice_pipeline(self) -> VoicePipelineModule:
        if self._voice_pipeline is None:
            self._voice_pipeline = VoicePipelineModule(state_dir=self.state_dir)
        return self._voice_pipeline

    @property
    def telegram(self) -> TelegramChannelManager:
        if self._telegram_manager is None:
            self._telegram_manager = TelegramChannelManager(
                state_dir=self.state_dir,
                voice_pipeline=self.voice_pipeline,
            )
        return self._telegram_manager

    def telegram_snapshot(self) -> dict[str, Any]:
        return self.telegram.snapshot()

    @property
    def zalo(self) -> ZaloChannelManager:
        if self._zalo_manager is None:
            self._zalo_manager = ZaloChannelManager(state_dir=self.state_dir)
        return self._zalo_manager

    def zalo_snapshot(self) -> dict[str, Any]:
        return self.zalo.snapshot()

    def runtime_snapshot(self) -> dict[str, Any]:
        telegram = self.telegram_snapshot()
        zalo = self.zalo_snapshot()
        voice_pipeline = self.voice_pipeline.snapshot()
        updated_at = (
            str(telegram.get("updated_at") or zalo.get("updated_at") or "").strip()
            or datetime.now(timezone.utc).isoformat()
        )
        status = "ready" if bool(telegram.get("available")) or bool(zalo.get("available")) else "planned"
        if status != "ready" and (str(telegram.get("status") or "") == "partial" or str(zalo.get("status") or "") == "partial"):
            status = "partial"
        available = bool(telegram.get("available")) or bool(zalo.get("available"))
        return {
            "updated_at": updated_at,
            "status": status,
            "available": available,
            "detail": (
                f"telegram={telegram.get('status') or 'planned'} | zalo={zalo.get('status') or 'planned'} "
                f"| auth={telegram.get('auth_status') or 'missing'}/{zalo.get('auth_status') or 'missing'} "
                f"| voice={voice_pipeline.get('status') or 'planned'}"
            ),
            "counters": {
                "telegram_allowed_chat_count": int((telegram.get("counters") or {}).get("allowed_chat_count") or 0),
                "zalo_allowed_user_count": int((zalo.get("counters") or {}).get("allowed_user_count") or 0),
                "voice_transcription_count": int((voice_pipeline.get("counters") or {}).get("transcription_count") or 0),
            },
            "telegram": telegram,
            "zalo": zalo,
            "voice_pipeline": voice_pipeline,
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="channel_gateway",
            module_version="0.1.0",
            enabled=True,
            owner="channel-gateway",
            capabilities=[
                CapabilityDescriptor(
                    name="channel_gateway.telegram_status",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["channel_gateway.telegram.status"],
                ),
                CapabilityDescriptor(
                    name="channel_gateway.telegram_webhook",
                    risk_class="external_side_effect",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=90,
                    failure_categories=["invalid_request", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "required": ["message"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["channel_gateway.telegram.webhook"],
                ),
                CapabilityDescriptor(
                    name="channel_gateway.telegram_voice_note",
                    risk_class="external_side_effect",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=120,
                    failure_categories=["invalid_request", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "required": ["message"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["channel_gateway.telegram.voice_note"],
                ),
                CapabilityDescriptor(
                    name="channel_gateway.zalo_status",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["channel_gateway.zalo.status"],
                ),
                CapabilityDescriptor(
                    name="channel_gateway.zalo_webhook",
                    risk_class="external_side_effect",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=90,
                    failure_categories=["invalid_request", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "required": ["message"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["channel_gateway.zalo.webhook"],
                ),
            ],
            health_endpoint="channel_gateway.health_snapshot",
            task_types=[
                "channel_gateway.telegram_status",
                "channel_gateway.telegram_webhook",
                "channel_gateway.telegram_voice_note",
                "channel_gateway.zalo_status",
                "channel_gateway.zalo_webhook",
            ],
            status="available",
            auth_status="partial",
        )

    def health_snapshot(self) -> HealthSnapshot:
        runtime = self.runtime_snapshot()
        return HealthSnapshot(
            status=str(runtime.get("status") or "unknown"),
            available=bool(runtime.get("available")),
            updated_at=str(runtime.get("updated_at") or None),
            detail=str(runtime.get("detail") or ""),
            counters=dict(runtime.get("counters") or {}),
            evidence={
                "telegram": runtime.get("telegram") or {},
                "zalo": runtime.get("zalo") or {},
                "voice_pipeline": runtime.get("voice_pipeline") or {},
            },
        )
