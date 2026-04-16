from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


TASK_PRIORITIES = {"low", "normal", "high"}
TASK_RESULT_STATUSES = {"completed", "blocked", "failed", "awaiting_confirmation", "preview"}
RISK_CLASSES = {"read_only", "local_write", "sandbox_write", "external_side_effect", "external_write"}
FAILURE_CATEGORIES = {
    "permission_denied",
    "verification_failed",
    "timeout",
    "external_service",
    "tool_unavailable",
    "sandbox_unavailable",
    "invalid_request",
    "command_parse",
}
HEALTH_STATUSES = {"pass", "degraded", "blocked", "available", "disabled", "missing", "unknown", "running", "planned"}


def _normalize_text_list(items: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for item in items:
        value = str(item or "").strip()
        if not value or value in seen:
            continue
        ordered.append(value)
        seen.add(value)
    return ordered


@dataclass
class CapabilityDescriptor:
    name: str
    risk_class: str
    dry_run_supported: bool = False
    confirmation_required: bool = False
    timeout_seconds: int = 60
    failure_categories: list[str] = field(default_factory=list)
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    retry_policy: str = "none"
    observability_events: list[str] = field(default_factory=list)

    def validate(self) -> list[str]:
        issues: list[str] = []
        if not str(self.name or "").strip():
            issues.append("missing_name")
        if str(self.risk_class or "").strip() not in RISK_CLASSES:
            issues.append(f"invalid_risk_class:{self.risk_class}")
        if int(self.timeout_seconds or 0) <= 0:
            issues.append("invalid_timeout")
        if not self.input_schema:
            issues.append("missing_input_schema")
        if not self.output_schema:
            issues.append("missing_output_schema")
        for category in _normalize_text_list(self.failure_categories):
            if category not in FAILURE_CATEGORIES:
                issues.append(f"invalid_failure_category:{category}")
        return issues

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ModuleManifest:
    module_name: str
    module_version: str
    enabled: bool
    owner: str
    capabilities: list[CapabilityDescriptor] = field(default_factory=list)
    health_endpoint: str = ""
    task_types: list[str] = field(default_factory=list)
    status: str = "available"
    auth_status: str = "not_required"

    def validate(self) -> list[str]:
        issues: list[str] = []
        module_name = str(self.module_name or "").strip()
        if not module_name:
            issues.append("missing_module_name")
        if not str(self.module_version or "").strip():
            issues.append("missing_module_version")
        if not str(self.owner or "").strip():
            issues.append("missing_owner")
        if not self.capabilities:
            issues.append("missing_capabilities")
        if not str(self.health_endpoint or "").strip():
            issues.append("missing_health_endpoint")
        if not self.task_types:
            issues.append("missing_task_types")
        if not str(self.status or "").strip():
            issues.append("missing_status")
        if str(self.status or "").strip() in HEALTH_STATUSES and self.enabled and self.status == "disabled":
            issues.append("enabled_disabled_status")
        for capability in self.capabilities:
            capability_name = str(capability.name or "").strip()
            if module_name and capability_name and not capability_name.startswith(f"{module_name}."):
                issues.append(f"capability_prefix_mismatch:{capability_name}")
            for issue in capability.validate():
                issues.append(f"capability:{capability_name or 'unknown'}:{issue}")
        return issues

    def capability_names(self) -> list[str]:
        return [item.name for item in self.capabilities]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ExecutionContext:
    trace_id: str | None = None
    session_id: str | None = None
    workflow_id: str | None = None
    task_budget: dict[str, Any] = field(default_factory=dict)
    runtime_mode: str | None = None
    policy_flags: dict[str, Any] = field(default_factory=dict)
    operator_id: str | None = None

    def validate(self) -> list[str]:
        return []

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskRequest:
    task_id: str
    task_type: str
    capability: str
    target: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    priority: str = "normal"
    risk_class: str = "read_only"
    dry_run: bool = False
    confirmed: bool = False
    trace_id: str | None = None
    session_id: str | None = None
    workflow_id: str | None = None

    def validate(self) -> list[str]:
        issues: list[str] = []
        if not str(self.task_id or "").strip():
            issues.append("missing_task_id")
        if not str(self.task_type or "").strip():
            issues.append("missing_task_type")
        if not str(self.capability or "").strip():
            issues.append("missing_capability")
        if str(self.priority or "").strip() not in TASK_PRIORITIES:
            issues.append(f"invalid_priority:{self.priority}")
        if str(self.risk_class or "").strip() not in RISK_CLASSES:
            issues.append(f"invalid_risk_class:{self.risk_class}")
        return issues

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TaskResult:
    task_id: str
    status: str
    detail: str
    failure_category: str | None = None
    artifacts: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)
    next_actions: list[str] = field(default_factory=list)
    module_name: str = ""
    capability: str = ""

    def validate(self) -> list[str]:
        issues: list[str] = []
        if not str(self.task_id or "").strip():
            issues.append("missing_task_id")
        if str(self.status or "").strip() not in TASK_RESULT_STATUSES:
            issues.append(f"invalid_status:{self.status}")
        if not str(self.module_name or "").strip():
            issues.append("missing_module_name")
        if not str(self.capability or "").strip():
            issues.append("missing_capability")
        category = str(self.failure_category or "").strip()
        if category and category not in FAILURE_CATEGORIES:
            issues.append(f"invalid_failure_category:{category}")
        return issues

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HealthSnapshot:
    status: str
    available: bool
    updated_at: str | None = None
    detail: str = ""
    counters: dict[str, Any] = field(default_factory=dict)
    evidence: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        issues: list[str] = []
        if not str(self.status or "").strip():
            issues.append("missing_status")
        return issues

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)
