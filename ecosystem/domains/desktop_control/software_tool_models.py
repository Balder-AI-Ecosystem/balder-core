"""Core tool action / result models and ``TaskRequest`` / ``TaskResult`` mapping (G5 + liên G1 desktop)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ecosystem.contracts import TaskRequest, TaskResult
from ecosystem.governance_layer.tool_registry import ToolAdapterContract

from .software_tool_helpers import _tool_capability_name


@dataclass
class ToolActionRequest:
    adapter_name: str
    action: str
    target: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    confirmed: bool = False
    policy_approved: bool = False
    confirmation_token: str | None = None
    timeout_seconds: int | None = None

    def to_task_request(
        self,
        *,
        task_id: str,
        contract: ToolAdapterContract | None = None,
        trace_id: str | None = None,
        session_id: str | None = None,
        workflow_id: str | None = None,
        priority: str = "normal",
    ) -> TaskRequest:
        return TaskRequest(
            task_id=task_id,
            task_type=_tool_capability_name(self.adapter_name, self.action),
            capability=_tool_capability_name(self.adapter_name, self.action),
            target=self.target,
            parameters=dict(self.parameters or {}),
            priority=priority,
            risk_class=str(contract.risk_class if contract is not None else "read_only"),
            dry_run=self.dry_run,
            confirmed=bool(self.confirmed or self.policy_approved),
            trace_id=trace_id,
            session_id=session_id,
            workflow_id=workflow_id,
        )


@dataclass
class PendingToolConfirmation:
    confirmation_token: str
    created_at: str
    adapter_name: str
    action: str
    target: str | None
    request: ToolActionRequest
    preview: dict[str, Any]


@dataclass
class ToolActionResult:
    request_id: str
    updated_at: str
    adapter_name: str
    action: str
    target: str | None
    status: str
    detail: str
    dry_run: bool
    confirmed: bool
    policy_approved: bool
    requires_confirmation: bool
    confirmation_token: str | None = None
    failure_category: str | None = None
    preview: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    path: str | None = None

    def to_task_result(
        self,
        *,
        contract: ToolAdapterContract | None = None,
        path: str | None = None,
    ) -> TaskResult:
        artifacts: dict[str, Any] = {}
        if self.preview:
            artifacts["preview"] = dict(self.preview)
        if self.output:
            artifacts["output"] = dict(self.output)
        if self.confirmation_token:
            artifacts["confirmation_token"] = self.confirmation_token
        if path:
            artifacts["path"] = path
        next_actions: list[str] = []
        if self.status == "awaiting_confirmation" and self.confirmation_token:
            next_actions.append("confirm_with_token")
        return TaskResult(
            task_id=self.request_id,
            status=self.status,
            detail=self.detail,
            failure_category=self.failure_category,
            artifacts=artifacts,
            evidence=dict((self.output or {}).get("evidence") or {}),
            next_actions=next_actions,
            module_name=self.adapter_name,
            capability=_tool_capability_name(self.adapter_name, self.action),
        )


class ToolAdapterRuntime:
    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        raise NotImplementedError

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        raise NotImplementedError
