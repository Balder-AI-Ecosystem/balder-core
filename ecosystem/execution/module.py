from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.execution.lab_runtime import LabRuntimeInspector
from ecosystem.execution.software_tools import ToolActionManager, ToolActionRequest


class ExecutionLabModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        tool_manager: ToolActionManager | None = None,
        lab_runtime_inspector: LabRuntimeInspector | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self._tool_manager = tool_manager
        self._lab_runtime_inspector = lab_runtime_inspector or LabRuntimeInspector(state_dir=self.state_dir)

    @property
    def tool_manager(self) -> ToolActionManager:
        if self._tool_manager is None:
            self._tool_manager = ToolActionManager(state_dir=self.state_dir, outputs_dir=self.outputs_dir)
        return self._tool_manager

    def execute_tool_action(self, request: ToolActionRequest) -> dict[str, Any]:
        return self.tool_manager.execute(request)

    async def execute_tool_action_async(self, request: ToolActionRequest) -> dict[str, Any]:
        return await asyncio.to_thread(self.execute_tool_action, request)

    async def run_lab_goal(self, goal: str, *, client, context: str, runner) -> str:
        return await runner(goal, client, context)

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="execution_lab",
            module_version="0.1.0",
            enabled=True,
            owner="execution-lab",
            capabilities=[
                CapabilityDescriptor(
                    name="execution_lab.execute_tool_action",
                    risk_class="local_write",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=120,
                    failure_categories=[
                        "invalid_request",
                        "permission_denied",
                        "timeout",
                        "tool_unavailable",
                        "external_service",
                    ],
                    input_schema={
                        "type": "object",
                        "required": ["adapter_name", "action"],
                    },
                    output_schema={
                        "type": "object",
                        "required": ["status", "detail"],
                    },
                    retry_policy="adapter_defined",
                    observability_events=["tool_action_started", "tool_action_completed"],
                ),
                CapabilityDescriptor(
                    name="execution_lab.run_lab_goal",
                    risk_class="sandbox_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=max(60, int(self.settings.ollama_generation_timeout)),
                    failure_categories=[
                        "sandbox_unavailable",
                        "verification_failed",
                        "timeout",
                        "invalid_request",
                    ],
                    input_schema={
                        "type": "object",
                        "required": ["goal"],
                    },
                    output_schema={
                        "type": "object",
                        "required": ["content"],
                    },
                    retry_policy="manual",
                    observability_events=["lab_run_started", "lab_run_completed"],
                ),
            ],
            health_endpoint="execution_lab.health_snapshot",
            task_types=["execution_lab.execute_tool_action", "execution_lab.run_lab_goal"],
            status="available",
            auth_status="not_required",
        )

    def health_snapshot(self) -> HealthSnapshot:
        manager = self.tool_manager
        contracts = list((getattr(manager, "contracts", {}) or {}).values())
        enabled_contracts = [item for item in contracts if bool(getattr(item, "enabled", False))]
        runtime_status, runtime_path = self._lab_runtime_inspector.inspect(
            requested_mode=self.settings.lab_sandbox_mode,
            docker_image=self.settings.lab_docker_image,
        )
        status = "available" if enabled_contracts else "degraded"
        detail = (
            f"tool_adapters_enabled={len(enabled_contracts)}/{len(contracts)} | "
            f"lab_mode={runtime_status.effective_mode} | reason={runtime_status.reason}"
        )
        return HealthSnapshot(
            status=status,
            available=bool(enabled_contracts),
            updated_at=datetime.now(timezone.utc).isoformat(),
            detail=detail,
            counters={
                "contract_count": len(contracts),
                "enabled_contract_count": len(enabled_contracts),
            },
            evidence={
                "lab_runtime_path": runtime_path,
                "lab_runtime": {
                    "requested_mode": runtime_status.requested_mode,
                    "effective_mode": runtime_status.effective_mode,
                    "supports_self_mutation": runtime_status.supports_self_mutation,
                    "reason": runtime_status.reason,
                },
            },
        )
