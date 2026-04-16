from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.research.method_registry import MethodRegistryManager
from ecosystem.research.pulse import ResearchPulseManager
from ecosystem.self_upgrade.autonomy import AutonomousEvolutionManager
from ecosystem.self_upgrade.engine import SCENARIOS, SafeSelfUpgradePipeline
from ecosystem.self_upgrade.self_audit import SelfAuditManager


SEAF_ROLE_IDS = (
    "scientist",
    "coder",
    "critic",
    "judge",
    "reviewer",
    "failure_analyzer",
    "news_agent",
)


class ResearchSelfEvolutionModule:
    def __init__(
        self,
        *,
        settings=None,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        external_brain_dir: Path | None = None,
        evolution_manager: AutonomousEvolutionManager | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.state_dir = state_dir or self.settings.state_dir
        self.outputs_dir = outputs_dir or self.settings.outputs_dir
        self.external_brain_dir = external_brain_dir or self.settings.external_brain_dir
        self.evolution_manager = evolution_manager or AutonomousEvolutionManager()

    def research_pulse_manager(self) -> ResearchPulseManager:
        return ResearchPulseManager(
            external_brain_dir=self.external_brain_dir,
            state_dir=self.state_dir,
            outputs_dir=self.outputs_dir,
        )

    def method_registry_manager(self) -> MethodRegistryManager:
        return MethodRegistryManager(
            external_brain_dir=self.external_brain_dir,
            state_dir=self.state_dir,
            outputs_dir=self.outputs_dir,
        )

    def self_audit_manager(self) -> SelfAuditManager:
        return SelfAuditManager(
            root_dir=self.settings.root_dir,
            state_dir=self.state_dir,
            external_brain_dir=self.external_brain_dir,
        )

    def safe_self_upgrade_pipeline(self) -> SafeSelfUpgradePipeline:
        return SafeSelfUpgradePipeline(getattr(self.evolution_manager, "client", None))

    async def run_autonomy_cycle(
        self,
        goals: list[str],
        *,
        allow_promotion: bool,
        step_callback=None,
    ):
        return await self.evolution_manager.run_cycle(
            goals,
            allow_promotion=allow_promotion,
            step_callback=step_callback,
        )

    def ready_scenarios(self) -> list[str]:
        root = self.settings.root_dir
        return [scenario.scenario_id for scenario in SCENARIOS if scenario.detect(root)]

    def runtime_snapshot(self) -> dict[str, Any]:
        autonomy_state = self._read_json(self.state_dir / "autonomy_state.json")
        method_registry = self._read_json(self.state_dir / "method_registry.json")
        experiment_specs = self._read_json(self.state_dir / "experiment_specs.json")
        source_health = self._read_json(self.state_dir / "source_health.json")
        upgrade_candidates = self._read_json(self.state_dir / "upgrade_candidates.json")
        failure_registry = self._read_json(self.state_dir / "failure_registry.json")
        ready_scenarios = self.ready_scenarios()
        updated_at = str(autonomy_state.get("updated_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        method_count = len(list(method_registry.get("items") or []))
        experiment_count = len(list(experiment_specs.get("items") or []))
        source_count = len(list(source_health.get("items") or []))
        candidate_count = len(list(upgrade_candidates.get("items") or []))
        failure_count = len(list(failure_registry.get("items") or []))
        if autonomy_state:
            status = str(autonomy_state.get("final_mode") or "available")
        elif ready_scenarios:
            status = "available"
        else:
            status = "missing"
        return {
            "updated_at": updated_at,
            "status": status,
            "available": True,
            "detail": (
                f"ready_scenarios={len(ready_scenarios)} | method_cards={method_count} | "
                f"experiment_specs={experiment_count} | seaf_roles={len(SEAF_ROLE_IDS)}"
            ),
            "counters": {
                "ready_scenario_count": len(ready_scenarios),
                "method_card_count": method_count,
                "experiment_spec_count": experiment_count,
                "source_health_count": source_count,
                "upgrade_candidate_count": candidate_count,
                "failure_case_count": failure_count,
                "seaf_role_count": len(SEAF_ROLE_IDS),
            },
            "ready_scenarios": ready_scenarios,
            "seaf_roles": list(SEAF_ROLE_IDS),
            "autonomy_state": autonomy_state,
            "method_registry": {
                "path": str(self.state_dir / "method_registry.json"),
                "count": method_count,
            },
            "experiment_specs": {
                "path": str(self.state_dir / "experiment_specs.json"),
                "count": experiment_count,
            },
            "source_health": {
                "path": str(self.state_dir / "source_health.json"),
                "count": source_count,
            },
            "upgrade_candidates": {
                "path": str(self.state_dir / "upgrade_candidates.json"),
                "count": candidate_count,
            },
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="research_self_evolution",
            module_version="0.1.0",
            enabled=True,
            owner="research-self-evolution",
            capabilities=[
                CapabilityDescriptor(
                    name="research_self_evolution.autonomy_cycle",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=600,
                    failure_categories=["tool_unavailable", "verification_failed", "timeout"],
                    input_schema={"type": "object", "required": ["goals", "allow_promotion"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="manual_review",
                    observability_events=["AUTONOMY_SELF_UPGRADE", "AUTONOMY_RESEARCH_MODE"],
                ),
                CapabilityDescriptor(
                    name="research_self_evolution.research_intake",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=300,
                    failure_categories=["tool_unavailable", "external_service", "timeout"],
                    input_schema={"type": "object", "required": ["goals"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="bounded_backoff",
                    observability_events=["RESEARCH_PULSE", "METHOD_REGISTRY"],
                ),
                CapabilityDescriptor(
                    name="research_self_evolution.self_audit",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=180,
                    failure_categories=["tool_unavailable", "verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["SELF_AUDIT"],
                ),
                CapabilityDescriptor(
                    name="research_self_evolution.safe_self_upgrade",
                    risk_class="sandbox_write",
                    dry_run_supported=False,
                    confirmation_required=False,
                    timeout_seconds=900,
                    failure_categories=["tool_unavailable", "verification_failed", "timeout"],
                    input_schema={"type": "object", "required": ["goal", "allow_promotion"]},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="manual_review",
                    observability_events=["SELF_UPGRADE_START", "SELF_UPGRADE_PROMOTION"],
                ),
            ],
            health_endpoint="research_self_evolution.health_snapshot",
            task_types=[
                "research_self_evolution.autonomy_cycle",
                "research_self_evolution.research_intake",
                "research_self_evolution.self_audit",
                "research_self_evolution.safe_self_upgrade",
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
                "ready_scenarios": list(runtime.get("ready_scenarios") or []),
                "autonomy_state": runtime.get("autonomy_state") or {},
            },
        )

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}
