from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.execution.browser_debug import BrowserDebugBridge
from ecosystem.execution.browser_extension import BrowserExtensionBridge
from ecosystem.execution.gui_broker import GuiBrokerClient


class BrowserAutomationModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        root_dir: Path | None = None,
        extension_bridge: BrowserExtensionBridge | None = None,
        debug_bridge: BrowserDebugBridge | None = None,
        gui_broker_client: GuiBrokerClient | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.root_dir = root_dir or settings.root_dir
        self._extension_bridge = extension_bridge
        self._debug_bridge = debug_bridge
        self._gui_broker_client = gui_broker_client

    @property
    def extension_bridge(self) -> BrowserExtensionBridge:
        if self._extension_bridge is None:
            self._extension_bridge = BrowserExtensionBridge(state_dir=self.state_dir, root_dir=self.root_dir)
        return self._extension_bridge

    @property
    def debug_bridge(self) -> BrowserDebugBridge:
        if self._debug_bridge is None:
            self._debug_bridge = BrowserDebugBridge(state_dir=self.state_dir, root_dir=self.root_dir)
        return self._debug_bridge

    @property
    def gui_broker_client(self) -> GuiBrokerClient:
        if self._gui_broker_client is None:
            self._gui_broker_client = GuiBrokerClient(state_dir=self.state_dir)
        return self._gui_broker_client

    def extension_snapshot(self) -> dict[str, Any]:
        return self.extension_bridge.snapshot()

    def debug_snapshot(self) -> dict[str, Any]:
        return self.debug_bridge.snapshot()

    def gui_broker_snapshot(self) -> dict[str, Any]:
        return self.gui_broker_client.snapshot()

    def runtime_snapshot(self) -> dict[str, Any]:
        extension = self.extension_snapshot()
        debug = self.debug_snapshot()
        gui = self.gui_broker_snapshot()
        extension_available = bool(extension.get("available"))
        debug_available = bool(debug.get("available"))
        gui_available = bool(gui.get("available"))

        if extension_available or debug_available:
            status = "available"
        elif gui_available:
            status = "degraded"
        elif any(str(item.get("status") or "").strip() not in {"", "missing"} for item in (extension, debug, gui)):
            status = "blocked"
        else:
            status = "missing"

        detail_parts = [
            f"extension={extension.get('status') or 'missing'}",
            f"debug={debug.get('status') or 'missing'}",
            f"gui={gui.get('status') or 'missing'}",
        ]
        updated_candidates = [
            str(extension.get("updated_at") or "").strip(),
            str(debug.get("updated_at") or "").strip(),
            str(gui.get("updated_at") or "").strip(),
        ]
        updated_at = next((item for item in updated_candidates if item), datetime.now(timezone.utc).isoformat())
        return {
            "updated_at": updated_at,
            "status": status,
            "available": extension_available or debug_available or gui_available,
            "detail": " | ".join(detail_parts),
            "counters": {
                "extension_pending_commands": int(extension.get("pending_commands") or 0),
                "extension_inflight_commands": int(extension.get("inflight_commands") or 0),
                "extension_failed_commands": int(extension.get("failed_commands") or 0),
                "gui_requests_pending": int(gui.get("requests_pending") or 0),
            },
            "browser_extension": extension,
            "browser_debug": debug,
            "gui_broker": gui,
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="browser_automation",
            module_version="0.1.0",
            enabled=True,
            owner="browser-automation",
            capabilities=[
                CapabilityDescriptor(
                    name="browser_automation.open_url",
                    risk_class="external_side_effect",
                    dry_run_supported=True,
                    confirmation_required=True,
                    timeout_seconds=120,
                    failure_categories=["timeout", "external_service", "tool_unavailable"],
                    input_schema={"type": "object", "required": ["target"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="adapter_defined",
                    observability_events=["tool.web_browser.start", "tool.web_browser.end"],
                ),
                CapabilityDescriptor(
                    name="browser_automation.fetch",
                    risk_class="external_side_effect",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=120,
                    failure_categories=["timeout", "external_service", "tool_unavailable"],
                    input_schema={"type": "object", "required": ["target"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="adapter_defined",
                    observability_events=["tool.web_browser.start", "tool.web_browser.end"],
                ),
                CapabilityDescriptor(
                    name="browser_automation.browser_session_observe",
                    risk_class="external_side_effect",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=120,
                    failure_categories=["timeout", "external_service", "tool_unavailable"],
                    input_schema={"type": "object", "required": ["target"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="adapter_defined",
                    observability_events=["tool.browser_session.start", "tool.browser_session.end"],
                ),
                CapabilityDescriptor(
                    name="browser_automation.browser_session_interact",
                    risk_class="external_side_effect",
                    dry_run_supported=True,
                    confirmation_required=True,
                    timeout_seconds=120,
                    failure_categories=["timeout", "external_service", "tool_unavailable"],
                    input_schema={"type": "object", "required": ["operation", "label"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="adapter_defined",
                    observability_events=["tool.browser_session.start", "tool.browser_session.end"],
                ),
                CapabilityDescriptor(
                    name="browser_automation.gui_broker",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["timeout", "tool_unavailable"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["tool.gui.start", "tool.gui.end"],
                ),
            ],
            health_endpoint="browser_automation.health_snapshot",
            task_types=[
                "browser_automation.open_url",
                "browser_automation.fetch",
                "browser_automation.browser_session_observe",
                "browser_automation.browser_session_interact",
                "browser_automation.gui_broker",
            ],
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
            counters=dict(runtime.get("counters") or {}),
            evidence={
                "browser_extension": runtime.get("browser_extension") or {},
                "browser_debug": runtime.get("browser_debug") or {},
                "gui_broker": runtime.get("gui_broker") or {},
            },
        )
