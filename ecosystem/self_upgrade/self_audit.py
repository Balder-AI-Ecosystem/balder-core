from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import get_model_roles
from ecosystem.observability.events import read_recent_events
from ecosystem.intelligence.self_model import (
    SelfBrainExporter,
    SelfModelIndexer,
    SelfModelManifestWriter,
    SelfRouteIndex,
    SelfStateSchemaIndex,
)
from ecosystem.self_upgrade.drift import DriftDetector, DriftFinding
from ecosystem.self_upgrade.engine import SCENARIOS
from ecosystem.skills import inspect_lab_runtime


LIVE_RUNTIME_COMPONENTS = (
    "apps/api.py",
    "apps/cli.py",
    "ecosystem/runtime/orchestrator.py",
    "ecosystem/runtime/scheduler.py",
    "ecosystem/kernel/intent/routing.py",
    "ecosystem/domains/memory/knowledge.py",
    "ecosystem/domains/memory/history.py",
    "ecosystem/domains/memory/strategy.py",
    "ecosystem/intelligence/llm_serving/client.py",
    "ecosystem/intelligence/llm_serving/models.py",
    "ecosystem/skills/sandbox.py",
    "ecosystem/research/pulse.py",
    "ecosystem/self_upgrade/autonomy.py",
    "ecosystem/self_upgrade/engine.py",
    "ecosystem/observability/events.py",
    "ecosystem/observability/tracing.py",
)
CRITICAL_PATHS = (
    "apps/cli.py",
    "apps/api.py",
    "ecosystem/runtime/orchestrator.py",
    "ecosystem/kernel/intent/routing.py",
    "ecosystem/domains/memory/knowledge.py",
    "ecosystem/intelligence/llm_serving/client.py",
)


@dataclass
class SystemSnapshot:
    snapshot_id: str
    created_at: str
    runtime_components: list[str]
    model_roles: dict[str, str]
    data_roots: dict[str, str]
    critical_paths: list[str]
    known_constraints: list[str]
    drift_summary: dict[str, int]


@dataclass
class FailureCase:
    failure_id: str
    source: str
    symptom: str
    root_cause_hypothesis: str
    frequency: int
    severity: str
    repro_steps: list[str]


@dataclass
class UpgradeCandidate:
    candidate_id: str
    title: str
    target_paths: list[str]
    expected_gain: str
    risk_level: str
    required_evals: list[str]
    rollback_plan: str
    source: str


@dataclass
class SelfAuditResult:
    snapshot_path: str
    failure_registry_path: str
    drift_report_path: str
    upgrade_candidates_path: str
    self_model_inventory_path: str
    self_model_route_index_path: str
    self_model_state_schema_path: str
    self_model_manifest_path: str
    self_brain_export_manifest_path: str
    self_brain_exported_count: int
    self_model_module_count: int
    self_model_route_count: int
    snapshot: SystemSnapshot
    failure_cases: list[FailureCase]
    drift_findings: list[DriftFinding]
    upgrade_candidates: list[UpgradeCandidate]


class SelfAuditManager:
    def __init__(
        self,
        *,
        root_dir: Path | None = None,
        state_dir: Path | None = None,
        external_brain_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.root_dir = root_dir or settings.root_dir
        self.state_dir = state_dir or settings.state_dir
        self.external_brain_dir = external_brain_dir or settings.external_brain_dir
        self.settings = settings
        self.drift_detector = DriftDetector(root_dir=self.root_dir, state_dir=self.state_dir)

    def run(
        self,
        *,
        ready_scenarios: list[str],
        deferred_upgrades: list[Any],
        research_queue_items: list[dict[str, Any]],
        lab_runtime: Any | None = None,
    ) -> SelfAuditResult:
        snapshot = self._build_snapshot(lab_runtime=lab_runtime)
        self_model_inventory, self_model_inventory_path = SelfModelIndexer(
            root_dir=self.root_dir,
            state_dir=self.state_dir,
        ).write()
        _, self_model_route_index_path = SelfRouteIndex(
            root_dir=self.root_dir,
            state_dir=self.state_dir,
        ).write()
        _, self_model_state_schema_path = SelfStateSchemaIndex(state_dir=self.state_dir).write()
        _, self_model_manifest_path = SelfModelManifestWriter(state_dir=self.state_dir).write(
            inventory_path=self_model_inventory_path,
            route_index_path=self_model_route_index_path,
            state_schema_path=self_model_state_schema_path,
            inventory_summary=asdict(self_model_inventory),
        )
        self_brain_export = SelfBrainExporter(
            external_brain_dir=self.external_brain_dir,
            state_dir=self.state_dir,
        ).export(
            inventory_path=self_model_inventory_path,
            route_index_path=self_model_route_index_path,
            state_schema_path=self_model_state_schema_path,
            manifest_path=self_model_manifest_path,
        )
        drift_findings, drift_report_path = self.drift_detector.scan(asdict(snapshot))
        snapshot.drift_summary = {
            "count": len(drift_findings),
            "high_severity": sum(1 for item in drift_findings if item.severity == "high"),
        }
        snapshot_path = self._write_json("system_snapshot.json", asdict(snapshot))
        failure_cases = self._mine_failures()
        failure_registry_path = self._write_json(
            "failure_registry.json",
            {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "items": [asdict(item) for item in failure_cases],
            },
        )
        upgrade_candidates = self._build_upgrade_candidates(ready_scenarios, deferred_upgrades, research_queue_items)
        upgrade_candidates_path = self._write_json(
            "upgrade_candidates.json",
            {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "items": [asdict(item) for item in upgrade_candidates],
            },
        )
        return SelfAuditResult(
            snapshot_path=snapshot_path,
            failure_registry_path=failure_registry_path,
            drift_report_path=drift_report_path,
            upgrade_candidates_path=upgrade_candidates_path,
            self_model_inventory_path=self_model_inventory_path,
            self_model_route_index_path=self_model_route_index_path,
            self_model_state_schema_path=self_model_state_schema_path,
            self_model_manifest_path=self_model_manifest_path,
            self_brain_export_manifest_path=self_brain_export.manifest_path,
            self_brain_exported_count=self_brain_export.exported_count,
            self_model_module_count=self_model_inventory.module_count,
            self_model_route_count=self_model_inventory.route_count,
            snapshot=snapshot,
            failure_cases=failure_cases,
            drift_findings=drift_findings,
            upgrade_candidates=upgrade_candidates,
        )

    def _build_snapshot(self, *, lab_runtime: Any | None = None) -> SystemSnapshot:
        if lab_runtime is None:
            lab_runtime, _ = inspect_lab_runtime(
                requested_mode=self.settings.lab_sandbox_mode,
                docker_image=self.settings.lab_docker_image,
                state_dir=self.state_dir,
                outputs_dir=self.settings.outputs_dir,
            )
        runtime_components = [relative for relative in LIVE_RUNTIME_COMPONENTS if (self.root_dir / relative).exists()]
        effective_mode = str(getattr(lab_runtime, "effective_mode", self.settings.lab_sandbox_mode))
        runtime_reason = str(getattr(lab_runtime, "reason", "") or "")
        writable_lab_ready = bool(
            getattr(lab_runtime, "writable_lab_ready", self.settings.lab_sandbox_mode == "docker")
        )
        constraints = [
            f"requested_lab_mode={self.settings.lab_sandbox_mode}",
            f"effective_lab_mode={effective_mode}",
            f"num_ctx={self.settings.model_num_ctx}",
            f"max_context_files={self.settings.max_context_files}",
            f"execution_enabled={self.settings.execution_enabled}",
        ]
        if runtime_reason:
            constraints.append(f"lab_runtime_reason={runtime_reason}")
        if not writable_lab_ready:
            constraints.append("writable_mutation_lab_unavailable")
        return SystemSnapshot(
            snapshot_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            created_at=datetime.now(timezone.utc).isoformat(),
            runtime_components=runtime_components,
            model_roles=get_model_roles(),
            data_roots={
                "knowledge": str(self.settings.knowledge_dir),
                "external_brain": str(self.settings.external_brain_dir),
                "logs": str(self.settings.logs_dir),
                "outputs": str(self.settings.outputs_dir),
                "state": str(self.settings.state_dir),
            },
            critical_paths=[relative for relative in CRITICAL_PATHS if (self.root_dir / relative).exists()],
            known_constraints=constraints,
            drift_summary={"count": 0, "high_severity": 0},
        )

    def _mine_failures(self) -> list[FailureCase]:
        events = read_recent_events(limit=300)
        grouped: dict[tuple[str, str], FailureCase] = {}
        for event in events:
            if event["kind"] == "error":
                symptom = event["message"] or event["label"]
                key = ("runtime_error", symptom)
                if key not in grouped:
                    grouped[key] = FailureCase(
                        failure_id=f"failure-{len(grouped) + 1}",
                        source="events.jsonl",
                        symptom=symptom,
                        root_cause_hypothesis="Recent runtime error event requires reproduction and classification.",
                        frequency=0,
                        severity="high",
                        repro_steps=["Replay the failing turn", "Check event log context around the failure"],
                    )
                grouped[key].frequency += 1

            if event["step"] == "EVALUATION" and "thap" in (event["message"] or "").lower():
                key = ("evaluation_low_score", event["message"])
                if key not in grouped:
                    grouped[key] = FailureCase(
                        failure_id=f"failure-{len(grouped) + 1}",
                        source="events.jsonl",
                        symptom=event["message"],
                        root_cause_hypothesis="Repeated low evaluation scores indicate unstable candidate quality or weak lab strategy.",
                        frequency=0,
                        severity="medium",
                        repro_steps=["Inspect candidate output", "Compare baseline and candidate evaluation traces"],
                    )
                grouped[key].frequency += 1
        return list(grouped.values())

    def _build_upgrade_candidates(
        self,
        ready_scenarios: list[str],
        deferred_upgrades: list[Any],
        research_queue_items: list[dict[str, Any]],
    ) -> list[UpgradeCandidate]:
        candidates: list[UpgradeCandidate] = []
        for scenario_id in ready_scenarios:
            scenario = next((item for item in SCENARIOS if item.scenario_id == scenario_id), None)
            if scenario is None:
                continue
            candidates.append(
                UpgradeCandidate(
                    candidate_id=f"scenario:{scenario.scenario_id}",
                    title=scenario.title,
                    target_paths=list(scenario.allowed_paths),
                    expected_gain=scenario.summary,
                    risk_level="low",
                    required_evals=["unit_tests", f"benchmark:{scenario.scenario_id}", "promotion_gate"],
                    rollback_plan="Restore files from isolated snapshot backup if candidate validation fails.",
                    source="self_layer",
                )
            )

        for item in research_queue_items:
            if str(item.get("action")) != "queue_experiment":
                continue
            candidates.append(
                UpgradeCandidate(
                    candidate_id=f"research:{item.get('opportunity_id')}",
                    title=str(item.get("title") or "Research experiment"),
                    target_paths=[],
                    expected_gain=str(item.get("rationale") or "Convert external research into a bounded experiment."),
                    risk_level="medium",
                    required_evals=["unit_tests", "regression_gate", "safety_suite"],
                    rollback_plan="Keep the change isolated to an experiment spec until it passes offline evals.",
                    source="signal_layer",
                )
            )

        for item in deferred_upgrades:
            candidates.append(
                UpgradeCandidate(
                    candidate_id=f"deferred:{getattr(item, 'upgrade_id', 'upgrade')}",
                    title=str(getattr(item, "title", "Deferred upgrade")),
                    target_paths=[],
                    expected_gain=str(getattr(item, "rationale", "Blocked by current ceiling.")),
                    risk_level="high",
                    required_evals=["capacity_review"],
                    rollback_plan="Do not promote until the runtime ceiling changes.",
                    source="runtime_compute_plane",
                )
            )
        return candidates

    def _write_json(self, filename: str, payload: dict[str, Any]) -> str:
        path = self.state_dir / filename
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)
