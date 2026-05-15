from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any

from ecosystem.contracts import HealthSnapshot, TaskRequest, TaskResult


SKILL_MODES = {"local_plugin", "service"}


@dataclass
class SkillCapability:
    id: str
    description: str
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    risk_level: str = "low"
    confirmation_required: bool = False
    retry_policy: str = "none"
    observability_events: list[str] = field(default_factory=list)

    def validate(self) -> list[str]:
        issues: list[str] = []
        if not str(self.id or "").strip():
            issues.append("missing_id")
        if not str(self.description or "").strip():
            issues.append("missing_description")
        if not self.input_schema:
            issues.append("missing_input_schema")
        if not self.output_schema:
            issues.append("missing_output_schema")
        return issues

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SkillManifest:
    name: str
    version: str
    mode: str
    entrypoint: str
    core_api: str
    capabilities: list[SkillCapability] = field(default_factory=list)
    permissions: dict[str, Any] = field(default_factory=dict)
    healthcheck: dict[str, Any] = field(default_factory=dict)
    timeout_ms: int = 60000
    enabled_by_default: bool = True
    service: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        issues: list[str] = []
        mode = str(self.mode or "").strip()
        if not str(self.name or "").strip():
            issues.append("missing_name")
        if not str(self.version or "").strip():
            issues.append("missing_version")
        if mode not in SKILL_MODES:
            issues.append(f"invalid_mode:{self.mode}")
        if not str(self.entrypoint or "").strip():
            issues.append("missing_entrypoint")
        if not str(self.core_api or "").strip():
            issues.append("missing_core_api")
        if int(self.timeout_ms or 0) <= 0:
            issues.append("invalid_timeout_ms")
        if not self.capabilities:
            issues.append("missing_capabilities")
        if not self.healthcheck:
            issues.append("missing_healthcheck")
        if mode == "service":
            if str(self.healthcheck.get("kind") or "").strip() != "http":
                issues.append("invalid_service_healthcheck_kind")
            if not str(self.healthcheck.get("url") or "").strip():
                issues.append("missing_service_healthcheck_url")
            if not str(self.service.get("base_url") or "").strip():
                issues.append("missing_service_base_url")
            if not str(self.service.get("execute_path") or "").strip():
                issues.append("missing_service_execute_path")
            if not str(self.service.get("health_path") or "").strip():
                issues.append("missing_service_health_path")
        for capability in self.capabilities:
            for issue in capability.validate():
                issues.append(f"capability:{capability.id or 'unknown'}:{issue}")
        return issues

    def capability_ids(self) -> list[str]:
        return [item.id for item in self.capabilities]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


class BaseSkill(ABC):
    @abstractmethod
    def manifest(self) -> SkillManifest:
        raise NotImplementedError

    @abstractmethod
    def healthcheck(self) -> HealthSnapshot:
        raise NotImplementedError

    @abstractmethod
    def execute(self, request: TaskRequest) -> TaskResult:
        raise NotImplementedError