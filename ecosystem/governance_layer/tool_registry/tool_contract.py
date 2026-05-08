from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.domains.connectors import ConnectorsModule
from ecosystem.contracts import CapabilityDescriptor, ModuleManifest

BROWSER_AGENT_CONTRACT_ACTIONS = (
    "build_page_state",
    "search",
    "navigate",
    "go_back",
    "wait",
    "click",
    "input",
    "upload_file",
    "scroll",
    "find_text",
    "send_keys",
    "evaluate_js",
    "switch_tab",
    "close_tab",
    "extract",
    "screenshot",
    "dropdown_options",
    "select_dropdown",
    "done",
)


EXTERNAL_RISK_CLASSES = {"external_side_effect", "external_write"}
BROWSER_AUTOMATION_ADAPTERS = {"web_browser", "browser_session", "browser_agent", "gui", "web_search", "web_crawler"}
CONNECTOR_ADAPTERS = {"google_drive", "gmail", "zalo"}


@dataclass
class ToolAdapterContract:
    name: str
    version: str
    enabled: bool
    status: str
    capabilities: list[str]
    risk_class: str
    auth_status: str = "not_required"
    dry_run_supported: bool = False
    confirmation_required: bool = False
    timeout_seconds: int = 60
    retry_policy: str = "none"
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    failure_categories: list[str] = field(default_factory=list)
    observability_events: list[str] = field(default_factory=list)

    def to_capability_descriptors(self) -> list[CapabilityDescriptor]:
        return [
            CapabilityDescriptor(
                name=f"{self.name}.{capability}",
                risk_class=self.risk_class,
                dry_run_supported=self.dry_run_supported,
                confirmation_required=self.confirmation_required,
                timeout_seconds=self.timeout_seconds,
                failure_categories=list(self.failure_categories),
                input_schema=dict(self.input_schema),
                output_schema=dict(self.output_schema),
                retry_policy=self.retry_policy,
                observability_events=list(self.observability_events),
            )
            for capability in self.capabilities
        ]

    def to_module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name=self.name,
            module_version=self.version,
            enabled=self.enabled,
            owner=_module_owner_for_adapter(self.name),
            capabilities=self.to_capability_descriptors(),
            health_endpoint=_health_endpoint_for_adapter(self.name),
            task_types=[descriptor.name for descriptor in self.to_capability_descriptors()],
            status=self.status,
            auth_status=self.auth_status,
        )


def _module_owner_for_adapter(adapter_name: str) -> str:
    if adapter_name in CONNECTOR_ADAPTERS:
        return "connectors"
    if adapter_name in BROWSER_AUTOMATION_ADAPTERS:
        return "browser-automation"
    return "execution-lab"


def _health_endpoint_for_adapter(adapter_name: str) -> str:
    if adapter_name == "gui":
        return "gui_broker_snapshot"
    if adapter_name in {"web_browser", "browser_session"}:
        return "browser_extension_snapshot"
    if adapter_name in CONNECTOR_ADAPTERS:
        return "connectors_health_snapshot"
    return "tool_adapter_registry_snapshot"


class ToolAdapterRegistry:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        connectors_module: ConnectorsModule | None = None,
    ) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "latest_tool_adapter_registry.json"
        self.connectors_module = connectors_module or ConnectorsModule(state_dir=self.state_dir)

    def write_default(self) -> dict[str, Any]:
        return self.write(self.default_contracts())

    def default_contract_map(self) -> dict[str, ToolAdapterContract]:
        return {item.name: item for item in self.default_contracts()}

    def write(self, contracts: list[ToolAdapterContract]) -> dict[str, Any]:
        validation = self.validate(contracts)
        manifests = self.module_manifests(contracts)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "overall_status": validation["overall_status"],
            "contract_count": len(contracts),
            "enabled_count": sum(1 for item in contracts if item.enabled),
            "module_count": len(manifests),
            "capability_count": sum(len(item.capabilities) for item in manifests),
            "issues": validation["issues"],
            "items": [asdict(item) for item in contracts],
            "manifests": [item.as_dict() for item in manifests],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "missing",
                "contract_count": 0,
                "enabled_count": 0,
                "module_count": 0,
                "capability_count": 0,
                "issues": ["Tool adapter registry has not been written yet."],
                "items": [],
                "manifests": [],
                "path": str(self.path),
            }
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            payload = {
                "updated_at": None,
                "overall_status": "unknown",
                "contract_count": 0,
                "enabled_count": 0,
                "module_count": 0,
                "capability_count": 0,
                "issues": ["Tool adapter registry could not be read."],
                "items": [],
                "manifests": [],
            }
        payload["path"] = str(self.path)
        return payload

    def validate(self, contracts: list[ToolAdapterContract]) -> dict[str, Any]:
        issues: list[str] = []
        seen: set[str] = set()
        for item in contracts:
            if item.name in seen:
                issues.append(f"duplicate_adapter:{item.name}")
            seen.add(item.name)
            if not item.capabilities:
                issues.append(f"missing_capabilities:{item.name}")
            if not item.input_schema:
                issues.append(f"missing_input_schema:{item.name}")
            if not item.output_schema:
                issues.append(f"missing_output_schema:{item.name}")
            if item.enabled and item.status != "available":
                issues.append(f"enabled_unavailable:{item.name}")
            if item.enabled and item.risk_class in EXTERNAL_RISK_CLASSES and not item.confirmation_required:
                issues.append(f"external_adapter_without_confirmation:{item.name}")
            if item.enabled and item.risk_class in EXTERNAL_RISK_CLASSES and not item.dry_run_supported:
                issues.append(f"external_adapter_without_dry_run:{item.name}")
            if item.timeout_seconds <= 0:
                issues.append(f"invalid_timeout:{item.name}")
        for manifest in self.module_manifests(contracts):
            for issue in manifest.validate():
                issues.append(f"invalid_manifest:{manifest.module_name}:{issue}")
        blocker_prefixes = (
            "duplicate_adapter:",
            "enabled_unavailable:",
            "external_adapter_without_confirmation:",
            "external_adapter_without_dry_run:",
            "invalid_timeout:",
            "invalid_manifest:",
        )
        if any(issue.startswith(blocker_prefixes) for issue in issues):
            overall_status = "blocked"
        elif issues:
            overall_status = "degraded"
        else:
            overall_status = "pass"
        return {"overall_status": overall_status, "issues": issues}

    def module_manifests(self, contracts: list[ToolAdapterContract] | None = None) -> list[ModuleManifest]:
        active_contracts = contracts if contracts is not None else self.default_contracts()
        return [item.to_module_manifest() for item in active_contracts]

    def default_contracts(self) -> list[ToolAdapterContract]:
        contracts = [
            ToolAdapterContract(
                name="local_files",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["read_workspace_files", "write_workspace_files"],
                risk_class="local_write",
                dry_run_supported=True,
                timeout_seconds=60,
                retry_policy="none",
                input_schema={"path": "string", "operation": "read|write"},
                output_schema={"path": "string", "status": "string"},
                failure_categories=["permission_denied", "verification_failed"],
                observability_events=["tool.local_files.start", "tool.local_files.end"],
            ),
            ToolAdapterContract(
                name="lab_sandbox",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["run_sandbox_command", "verify_artifact"],
                risk_class="sandbox_write",
                dry_run_supported=True,
                timeout_seconds=300,
                retry_policy="bounded_backoff",
                input_schema={"command": "list[string]", "timeout_seconds": "integer"},
                output_schema={"return_code": "integer", "stdout": "string", "stderr": "string"},
                failure_categories=["sandbox_unavailable", "timeout", "permission_denied"],
                observability_events=["tool.lab.start", "tool.lab.end"],
            ),
            ToolAdapterContract(
                name="terminal_bench",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["run_terminal_bench_task", "collect_agent_log_summary"],
                risk_class="sandbox_write",
                dry_run_supported=False,
                timeout_seconds=3600,
                retry_policy="none",
                input_schema={"task_id": "string|list[string]", "run_id": "string"},
                output_schema={"accuracy": "float", "results_path": "string"},
                failure_categories=["sandbox_unavailable", "timeout", "command_parse", "verification_failed"],
                observability_events=["benchmark.terminal_bench.start", "benchmark.terminal_bench.end"],
            ),
            ToolAdapterContract(
                name="product_readiness",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["evaluate_product_readiness_gates"],
                risk_class="read_only",
                dry_run_supported=True,
                timeout_seconds=60,
                retry_policy="none",
                input_schema={"target_mode": "dev|beta|rc|prod"},
                output_schema={"overall_status": "pass|degraded|blocked", "gates": "list"},
                failure_categories=["verification_failed"],
                observability_events=["eval.product_readiness.start", "eval.product_readiness.end"],
            ),
            ToolAdapterContract(
                name="zalo",
                version="planned",
                enabled=False,
                status="planned",
                capabilities=["send_message", "read_thread"],
                risk_class="external_side_effect",
                auth_status="missing",
                dry_run_supported=True,
                confirmation_required=True,
                timeout_seconds=60,
                retry_policy="bounded_backoff",
                input_schema={"thread_id": "string", "message": "string", "dry_run": "boolean"},
                output_schema={"status": "string", "provider_message_id": "string|null"},
                failure_categories=["tool_unavailable", "external_service", "permission_denied"],
                observability_events=["tool.zalo.request", "tool.zalo.response"],
            ),
            ToolAdapterContract(
                name="web_browser",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["fetch", "open_url"],
                risk_class="external_side_effect",
                auth_status="not_required",
                dry_run_supported=True,
                confirmation_required=True,
                timeout_seconds=120,
                retry_policy="bounded_backoff",
                input_schema={
                    "action": "fetch|open_url",
                    "target": "string",
                    "parameters": "object",
                    "dry_run": "boolean",
                    "confirmed": "boolean",
                    "confirmation_token": "string|null",
                },
                output_schema={
                    "status": "preview|awaiting_confirmation|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                    "confirmation_token": "string|null",
                },
                failure_categories=["tool_unavailable", "external_service", "timeout"],
                observability_events=["tool.web.request", "tool.web.response"],
            ),
            ToolAdapterContract(
                name="web_search",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["search_news", "search_web", "search_source"],
                risk_class="read_only",
                auth_status="not_required",
                dry_run_supported=True,
                confirmation_required=False,
                timeout_seconds=60,
                retry_policy="bounded_backoff",
                input_schema={
                    "action": "search_news|search_web|search_source",
                    "target": "string",
                    "parameters": "object",
                    "dry_run": "boolean",
                },
                output_schema={
                    "status": "preview|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                },
                failure_categories=["invalid_request", "external_service", "timeout"],
                observability_events=["tool.web_search.request", "tool.web_search.response"],
            ),
            ToolAdapterContract(
                name="web_crawler",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["crawl_url", "crawl_for_news", "extract_content"],
                risk_class="read_only",
                auth_status="not_required",
                dry_run_supported=True,
                confirmation_required=False,
                timeout_seconds=90,
                retry_policy="bounded_backoff",
                input_schema={
                    "action": "crawl_url|crawl_for_news|extract_content",
                    "target": "string",
                    "parameters": "object",
                    "dry_run": "boolean",
                },
                output_schema={
                    "status": "preview|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                },
                failure_categories=["invalid_request", "external_service", "timeout"],
                observability_events=["tool.web_crawler.request", "tool.web_crawler.response"],
            ),
            ToolAdapterContract(
                name="browser_session",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=["observe_page", "type_text", "click_text", "fill_field", "fill_form", "follow_link"],
                risk_class="external_side_effect",
                auth_status="not_required",
                dry_run_supported=True,
                confirmation_required=True,
                timeout_seconds=120,
                retry_policy="manual_review",
                input_schema={
                    "action": "observe_page|type_text|click_text|fill_field|fill_form|follow_link",
                    "target": "string|null",
                    "parameters": "object",
                    "dry_run": "boolean",
                    "confirmed": "boolean",
                    "confirmation_token": "string|null",
                },
                output_schema={
                    "status": "preview|awaiting_confirmation|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                    "confirmation_token": "string|null",
                    "page_state": "object|null",
                },
                failure_categories=["tool_unavailable", "timeout", "verification_failed"],
                observability_events=["tool.browser_session.request", "tool.browser_session.response"],
            ),
            ToolAdapterContract(
                name="browser_agent",
                version="0.2",
                enabled=True,
                status="available",
                capabilities=list(BROWSER_AGENT_CONTRACT_ACTIONS),
                risk_class="external_side_effect",
                auth_status="not_required",
                dry_run_supported=True,
                confirmation_required=True,
                timeout_seconds=120,
                retry_policy="manual_review",
                input_schema={
                    "action": "|".join(BROWSER_AGENT_CONTRACT_ACTIONS),
                    "target": "string|null",
                    "parameters": "object",
                    "allowed_domains": "list[string]",
                    "dry_run": "boolean",
                    "confirmed": "boolean",
                    "confirmation_token": "string|null",
                },
                output_schema={
                    "status": "preview|awaiting_confirmation|completed|blocked|failed",
                    "extracted_content": "string",
                    "evidence": "object",
                    "error": "string",
                    "history": "object|null",
                },
                failure_categories=["tool_unavailable", "timeout", "verification_failed", "permission_denied"],
                observability_events=["tool.browser_agent.request", "tool.browser_agent.response"],
            ),
            ToolAdapterContract(
                name="gui",
                version="1.0",
                enabled=True,
                status="available",
                capabilities=[
                    "open_path",
                    "launch_process",
                    "list_windows",
                    "capture_screen",
                    "send_keys",
                    "activate_window",
                    "click_point",
                    "ocr_image",
                    "terminate_process",
                ],
                risk_class="external_side_effect",
                auth_status="not_required",
                dry_run_supported=True,
                confirmation_required=True,
                timeout_seconds=120,
                retry_policy="manual_review",
                input_schema={
                    "action": "open_path|launch_process|list_windows|capture_screen|send_keys|activate_window|click_point|ocr_image|terminate_process",
                    "target": "string|null",
                    "parameters": "object",
                    "dry_run": "boolean",
                    "confirmed": "boolean",
                    "confirmation_token": "string|null",
                },
                output_schema={
                    "status": "preview|awaiting_confirmation|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                    "confirmation_token": "string|null",
                },
                failure_categories=["tool_unavailable", "timeout", "verification_failed"],
                observability_events=["tool.gui.request", "tool.gui.response"],
            ),
        ]
        contracts.extend(self._google_workspace_contracts())
        return contracts

    def _google_workspace_contracts(self) -> list[ToolAdapterContract]:
        snapshot = self.connectors_module.google_workspace_refresh()
        items = {
            str(item.get("name") or ""): item
            for item in list(snapshot.get("items") or [])
            if isinstance(item, dict)
        }
        drive = items.get("google_drive", {})
        gmail = items.get("gmail", {})
        drive_ready = self._connector_contract_ready(drive)
        gmail_ready = self._connector_contract_ready(gmail)
        return [
            ToolAdapterContract(
                name="google_drive",
                version="0.1",
                enabled=drive_ready,
                status="available" if drive_ready else "disabled",
                capabilities=["list_files", "get_file"],
                risk_class="read_only",
                auth_status=str(drive.get("auth_status") or "not_configured"),
                dry_run_supported=True,
                confirmation_required=False,
                timeout_seconds=60,
                retry_policy="bounded_backoff",
                input_schema={
                    "action": "list_files|get_file",
                    "target": "string|null",
                    "parameters": "object",
                    "dry_run": "boolean",
                },
                output_schema={
                    "status": "preview|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                },
                failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                observability_events=["tool.google_drive.request", "tool.google_drive.response"],
            ),
            ToolAdapterContract(
                name="gmail",
                version="0.1",
                enabled=gmail_ready,
                status="available" if gmail_ready else "disabled",
                capabilities=["list_labels", "list_messages", "get_message"],
                risk_class="read_only",
                auth_status=str(gmail.get("auth_status") or "not_configured"),
                dry_run_supported=True,
                confirmation_required=False,
                timeout_seconds=60,
                retry_policy="bounded_backoff",
                input_schema={
                    "action": "list_labels|list_messages|get_message",
                    "target": "string|null",
                    "parameters": "object",
                    "dry_run": "boolean",
                },
                output_schema={
                    "status": "preview|completed|blocked|failed",
                    "preview": "object",
                    "output": "object",
                },
                failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                observability_events=["tool.gmail.request", "tool.gmail.response"],
            ),
        ]

    def _connector_contract_ready(self, item: dict[str, Any]) -> bool:
        if str(item.get("status") or "").strip() != "ready":
            return False
        settings = get_settings()
        if Path(self.state_dir).resolve() == Path(settings.state_dir).resolve():
            return True
        candidate_paths = (
            item.get("credentials_path"),
            item.get("token_path"),
            item.get("service_account_path"),
        )
        if not any(str(value or "").strip() for value in candidate_paths):
            return True
        return any(self._path_within_state_dir(value) for value in candidate_paths)

    def _path_within_state_dir(self, raw_path: Any) -> bool:
        value = str(raw_path or "").strip()
        if not value:
            return False
        try:
            path = Path(value).resolve()
            state_dir = Path(self.state_dir).resolve()
        except OSError:
            return False
        try:
            path.relative_to(state_dir)
            return True
        except ValueError:
            return False
