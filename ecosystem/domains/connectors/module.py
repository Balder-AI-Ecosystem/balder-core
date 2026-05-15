from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.domains.connectors.google_workspace import GoogleWorkspaceConnectorManager
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest


class ConnectorsModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        google_workspace_manager: GoogleWorkspaceConnectorManager | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self._google_workspace_manager = google_workspace_manager

    @property
    def google_workspace(self) -> GoogleWorkspaceConnectorManager:
        if self._google_workspace_manager is None:
            self._google_workspace_manager = GoogleWorkspaceConnectorManager(state_dir=self.state_dir)
        return self._google_workspace_manager

    def google_workspace_snapshot(self) -> dict[str, Any]:
        return self.google_workspace.snapshot()

    def google_workspace_refresh(self) -> dict[str, Any]:
        return self.google_workspace.refresh()

    def google_workspace_start_oauth(self, connector_name: str, *, redirect_uri: str | None = None) -> dict[str, Any]:
        return self.google_workspace.start_oauth(connector_name, redirect_uri=redirect_uri)

    def google_workspace_exchange_oauth_code(
        self,
        connector_name: str,
        *,
        code: str,
        state: str,
        redirect_uri: str | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        return self.google_workspace.exchange_oauth_code(
            connector_name,
            code=code,
            state=state,
            redirect_uri=redirect_uri,
            timeout_seconds=timeout_seconds,
        )

    def google_workspace_oauth_session(self, state: str) -> dict[str, Any]:
        return self.google_workspace.oauth_session(state)

    def runtime_snapshot(self) -> dict[str, Any]:
        google_workspace = self.google_workspace_snapshot()
        overall_status = str(google_workspace.get("overall_status") or "missing")
        available = overall_status in {"ready", "partial"}
        ready_count = int(google_workspace.get("ready_count") or 0)
        connector_count = int(google_workspace.get("connector_count") or 0)
        updated_at = str(google_workspace.get("updated_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        return {
            "updated_at": updated_at,
            "status": overall_status,
            "available": available,
            "detail": f"google_workspace={overall_status} | ready={ready_count}/{connector_count}",
            "counters": {
                "connector_count": connector_count,
                "ready_count": ready_count,
                "enabled_count": int(google_workspace.get("enabled_count") or 0),
                "issue_count": len(list(google_workspace.get("issues") or [])),
            },
            "google_workspace": google_workspace,
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="connectors",
            module_version="0.1.0",
            enabled=True,
            owner="connectors",
            capabilities=[
                CapabilityDescriptor(
                    name="connectors.google_workspace_status",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["tool_unavailable", "verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["connectors.google_workspace.snapshot"],
                ),
                CapabilityDescriptor(
                    name="connectors.google_workspace_oauth",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "verification_failed", "permission_denied"],
                    input_schema={"type": "object", "required": ["connector_name", "operation"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="manual_review",
                    observability_events=["connectors.google_workspace.oauth.start", "connectors.google_workspace.oauth.exchange"],
                ),
                CapabilityDescriptor(
                    name="connectors.google_workspace_read",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "required": ["connector_name", "action"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["tool.google_drive.request", "tool.gmail.request"],
                ),
            ],
            health_endpoint="connectors.health_snapshot",
            task_types=[
                "connectors.google_workspace_status",
                "connectors.google_workspace_oauth",
                "connectors.google_workspace_read",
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
            evidence={"google_workspace": runtime.get("google_workspace") or {}},
        )
