from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from ecosystem.config import get_settings
from ecosystem.evals import EvalRegistry, EvalRunner
from ecosystem.execution.lab_runtime import LabRuntimeInspector
from ecosystem.governance import PromotionGate
from ecosystem.hardware import HardwareProfiler
from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles
from ecosystem.observability.events import emit_event
from ecosystem.research.method_registry import MethodRegistryManager
from ecosystem.research import ResearchPulseManager
from ecosystem.runtime.context_budget import ContextBudgetManager
from ecosystem.self_upgrade.self_audit import SelfAuditManager
from ecosystem.self_upgrade.engine import SCENARIOS, SafeSelfUpgradePipeline, SelfUpgradeRunResult
from ecosystem.serving import ServingPolicyBuilder


MODEL_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)b", re.IGNORECASE)


@dataclass
class PhysicalProfile:
    server_available: bool
    reasoning_model: str
    coder_model: str
    fast_model: str
    intent_model: str
    reasoning_billions: float
    coder_billions: float
    sandbox_mode: str
    docker_ready: bool
    lab_runtime_reason: str = ""
    docker_binary_available: bool = False
    docker_daemon_available: bool = False
    docker_image_available: bool = False


@dataclass
class DeferredUpgrade:
    upgrade_id: str
    title: str
    blocked_by: str
    requires: list[str]
    rationale: str


@dataclass
class ResearchAgenda:
    mode: str
    goals: list[str]
    focus_areas: list[str]
    reason: str
    backlog_path: str


@dataclass
class AutonomyCycleResult:
    run_id: str
    profile: PhysicalProfile
    ready_scenarios_before: list[str]
    ready_scenarios_after: list[str]
    deferred_upgrades: list[DeferredUpgrade]
    research_pulse_report_path: str | None
    research_queue_path: str | None
    research_signal_store_path: str | None
    self_upgrade_report_path: str | None
    research_agenda_path: str | None
    autonomy_state_path: str
    backlog_path: str
    final_mode: str
    system_snapshot_path: str | None = None
    failure_registry_path: str | None = None
    drift_report_path: str | None = None
    upgrade_candidates_path: str | None = None
    self_model_inventory_path: str | None = None
    self_model_route_index_path: str | None = None
    self_model_state_schema_path: str | None = None
    self_model_manifest_path: str | None = None
    self_brain_export_manifest_path: str | None = None
    method_registry_path: str | None = None
    experiment_specs_path: str | None = None
    study_queue_path: str | None = None
    experiment_queue_path: str | None = None
    capacity_backlog_path: str | None = None
    source_registry_path: str | None = None
    source_coverage_path: str | None = None
    source_health_path: str | None = None
    rejected_signals_path: str | None = None
    world_promotion_manifest_path: str | None = None
    knowledge_gap_backlog_path: str | None = None
    lab_runtime_path: str | None = None
    eval_registry_path: str | None = None
    eval_run_path: str | None = None
    promotion_decision_path: str | None = None
    compute_profile_path: str | None = None
    model_role_registry_path: str | None = None
    serving_policy_path: str | None = None
    context_budget_path: str | None = None


class AutonomousEvolutionManager:
    def __init__(self, client: LLMClient | None = None) -> None:
        self.settings = get_settings()
        self.client = client or LLMClient()

    async def run_cycle(
        self,
        goals: list[str],
        *,
        allow_promotion: bool,
        step_callback: Callable[[str, str, dict[str, Any]], None] | None = None,
    ) -> AutonomyCycleResult:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self._notify_workflow_step(
            step_callback,
            "start",
            "runtime_compute",
            detail="Assessing runtime compute profile and LAB readiness.",
        )
        try:
            lab_runtime, lab_runtime_path = LabRuntimeInspector().inspect(
                requested_mode=self.settings.lab_sandbox_mode,
                docker_image=self.settings.lab_docker_image,
            )
            profile = self._assess_profile(lab_runtime)
            hardware_profile, compute_profile_path = HardwareProfiler().assess(
                server_available=profile.server_available,
                sandbox_mode=profile.sandbox_mode,
            )
            role_registry, model_role_registry_path, serving_policy, serving_policy_path = ServingPolicyBuilder().build(hardware_profile)
            context_budgets, context_budget_path = ContextBudgetManager().build()
            eval_registry_path = EvalRegistry().write_default()
            emit_event(
                "progress",
                {
                    "step": "RUNTIME_COMPUTE_PROFILE",
                    "message": "Updated compute profile, model-role registry, serving policy, and LAB runtime readiness.",
                    "compute_profile_path": compute_profile_path,
                    "lab_runtime_path": lab_runtime_path,
                },
            )
            self._notify_workflow_step(
                step_callback,
                "complete",
                "runtime_compute",
                detail="Runtime compute profile and LAB readiness were captured.",
                output_artifacts={
                    "compute_profile": compute_profile_path,
                    "lab_runtime": lab_runtime_path,
                    "model_role_registry": model_role_registry_path,
                    "serving_policy": serving_policy_path,
                    "context_budget": context_budget_path,
                    "eval_registry": eval_registry_path,
                },
            )
        except Exception as exc:
            self._notify_workflow_step(
                step_callback,
                "fail",
                "runtime_compute",
                message="Runtime compute profile step failed.",
                error=str(exc),
            )
            raise

        self._notify_workflow_step(
            step_callback,
            "start",
            "research_intake",
            detail="Collecting research pulse and normalizing method registry.",
        )
        try:
            ready_before = self._detect_ready_scenarios()
            deferred = self._build_deferred_upgrades(profile)
            pulse_result = await ResearchPulseManager(self.client).run(goals, hardware_profile)
            method_registry_result = MethodRegistryManager().build_from_opportunities(run_id, pulse_result.opportunities)
            emit_event(
                "progress",
                {
                    "step": "METHOD_REGISTRY",
                    "message": f"Normalized {method_registry_result.card_count} method card(s) from external signals.",
                    "method_registry_path": method_registry_result.registry_path,
                },
            )
            self._notify_workflow_step(
                step_callback,
                "complete",
                "research_intake",
                detail="Research pulse and method registry are ready.",
                output_artifacts={
                    "research_pulse_report": pulse_result.report_path,
                    "research_queue": pulse_result.queue_path,
                    "research_signal_store": pulse_result.store_path,
                    "method_registry": method_registry_result.registry_path,
                    "experiment_specs": method_registry_result.experiment_specs_path,
                },
            )
        except Exception as exc:
            self._notify_workflow_step(
                step_callback,
                "fail",
                "research_intake",
                message="Research intake step failed.",
                error=str(exc),
            )
            raise

        self._notify_workflow_step(
            step_callback,
            "start",
            "self_audit",
            detail="Running self audit and writing deferred backlog.",
        )
        try:
            audit_result = SelfAuditManager().run(
                ready_scenarios=ready_before,
                deferred_upgrades=deferred,
                research_queue_items=[asdict(item) for item in pulse_result.opportunities],
                lab_runtime=lab_runtime,
            )
            emit_event(
                "progress",
                {
                    "step": "SELF_AUDIT",
                    "message": (
                        f"Self audit completed with {len(audit_result.upgrade_candidates)} upgrade candidate(s), "
                        f"{len(audit_result.failure_cases)} failure case(s), and "
                        f"{audit_result.self_model_module_count} indexed module(s)."
                    ),
                    "snapshot_path": audit_result.snapshot_path,
                    "self_model_inventory_path": audit_result.self_model_inventory_path,
                    "self_model_manifest_path": audit_result.self_model_manifest_path,
                    "self_brain_export_manifest_path": audit_result.self_brain_export_manifest_path,
                },
            )
            backlog_path = self._write_backlog(run_id, profile, deferred)
            self._notify_workflow_step(
                step_callback,
                "complete",
                "self_audit",
                detail="Self audit and backlog generation completed.",
                output_artifacts={
                    "system_snapshot": audit_result.snapshot_path,
                    "failure_registry": audit_result.failure_registry_path,
                    "drift_report": audit_result.drift_report_path,
                    "upgrade_candidates": audit_result.upgrade_candidates_path,
                    "self_model_inventory": audit_result.self_model_inventory_path,
                    "self_model_manifest": audit_result.self_model_manifest_path,
                    "self_brain_export_manifest": audit_result.self_brain_export_manifest_path,
                    "deferred_backlog": backlog_path,
                },
            )
        except Exception as exc:
            self._notify_workflow_step(
                step_callback,
                "fail",
                "self_audit",
                message="Self audit step failed.",
                error=str(exc),
            )
            raise

        self_upgrade_report_path: str | None = None
        eval_run_path: str | None = None
        promotion_decision_path: str | None = None
        selected_candidate_id = "none"
        self._notify_workflow_step(
            step_callback,
            "start",
            "upgrade_or_research",
            detail="Executing self-upgrade when safe, otherwise switching to research mode.",
        )
        try:
            if ready_before:
                selected_candidate_id = (
                    audit_result.upgrade_candidates[0].candidate_id
                    if audit_result.upgrade_candidates
                    else f"scenario:{ready_before[0]}"
                )
                emit_event(
                    "progress",
                    {
                        "step": "AUTONOMY_SELF_UPGRADE",
                        "message": f"Executing safe self-upgrade cycle with {len(ready_before)} ready scenario(s).",
                    },
                )
                pipeline = SafeSelfUpgradePipeline(self.client)
                upgrade_result = await pipeline.run(
                    self._build_upgrade_goal(goals, ready_before, pulse_result.opportunities),
                    allow_promotion=allow_promotion,
                )
                self_upgrade_report_path = upgrade_result.report_path
                if upgrade_result.selected_plan is not None:
                    selected_candidate_id = f"scenario:{upgrade_result.selected_plan.scenario_id}"
                eval_run, eval_run_path = EvalRunner().evaluate_self_upgrade(
                    run_id=run_id,
                    candidate_id=selected_candidate_id,
                    review=upgrade_result.review,
                    baseline=upgrade_result.baseline,
                    candidate=upgrade_result.candidate,
                    promotion=upgrade_result.promotion,
                )
                promotion_decision, promotion_decision_path = PromotionGate().decide(
                    run_id=run_id,
                    candidate_id=selected_candidate_id,
                    eval_run=eval_run,
                    allow_promotion=allow_promotion,
                    promotion=upgrade_result.promotion,
                )
                emit_event(
                    "progress",
                    {
                        "step": "EVAL_GOVERNANCE",
                        "message": (
                            f"Evaluation and promotion gate completed for {selected_candidate_id} "
                            f"with verdict {promotion_decision.verdict}."
                        ),
                        "eval_run_path": eval_run_path,
                        "promotion_decision_path": promotion_decision_path,
                    },
                )
            else:
                upgrade_result = None
                promotion_decision, promotion_decision_path = PromotionGate().decide(
                    run_id=run_id,
                    candidate_id=selected_candidate_id,
                    eval_run=None,
                    allow_promotion=allow_promotion,
                    promotion=SimpleNamespace(rollback_triggered=False, success=False),
                )

            ready_after = self._detect_ready_scenarios()
            research_agenda_path: str | None = None
            final_mode = "self_upgrade" if ready_after else "research"
            if final_mode == "research":
                agenda = self._build_research_agenda(goals, backlog_path)
                research_agenda_path = self._write_research_agenda(run_id, agenda)
                emit_event(
                    "progress",
                    {
                        "step": "AUTONOMY_RESEARCH_MODE",
                        "message": "No further safe self-upgrades remain within the current physical ceiling. Switching to research mode.",
                        "research_agenda_path": research_agenda_path,
                    },
                )
            self._notify_workflow_step(
                step_callback,
                "complete",
                "upgrade_or_research",
                detail="Upgrade/research decision completed.",
                output_artifacts={
                    "self_upgrade_report": self_upgrade_report_path,
                    "eval_run": eval_run_path,
                    "promotion_decision": promotion_decision_path,
                    "research_agenda": research_agenda_path,
                },
            )
        except Exception as exc:
            self._notify_workflow_step(
                step_callback,
                "fail",
                "upgrade_or_research",
                message="Upgrade or research decision step failed.",
                error=str(exc),
            )
            raise

        self._notify_workflow_step(
            step_callback,
            "start",
            "finalize_state",
            detail="Persisting autonomy state and final result artifacts.",
        )
        try:
            autonomy_state_path = self._write_state(
                run_id=run_id,
                profile=profile,
                ready_before=ready_before,
                ready_after=ready_after,
                deferred=deferred,
                final_mode=final_mode,
                research_pulse_report_path=pulse_result.report_path,
                research_queue_path=pulse_result.queue_path,
                research_signal_store_path=pulse_result.store_path,
                self_upgrade_report_path=self_upgrade_report_path,
                research_agenda_path=research_agenda_path,
                backlog_path=backlog_path,
                self_layer={
                    "snapshot_path": audit_result.snapshot_path,
                    "failure_registry_path": audit_result.failure_registry_path,
                    "drift_report_path": audit_result.drift_report_path,
                    "upgrade_candidates_path": audit_result.upgrade_candidates_path,
                    "self_model_inventory_path": audit_result.self_model_inventory_path,
                    "self_model_route_index_path": audit_result.self_model_route_index_path,
                    "self_model_state_schema_path": audit_result.self_model_state_schema_path,
                    "self_model_manifest_path": audit_result.self_model_manifest_path,
                    "self_brain_export_manifest_path": audit_result.self_brain_export_manifest_path,
                    "self_brain_exported_count": audit_result.self_brain_exported_count,
                    "failure_count": len(audit_result.failure_cases),
                    "candidate_count": len(audit_result.upgrade_candidates),
                    "self_model_module_count": audit_result.self_model_module_count,
                    "self_model_route_count": audit_result.self_model_route_count,
                },
                research_layer={
                    "method_registry_path": method_registry_result.registry_path,
                    "experiment_specs_path": method_registry_result.experiment_specs_path,
                    "method_card_count": method_registry_result.card_count,
                    "experiment_spec_count": method_registry_result.experiment_count,
                    "report_path": method_registry_result.report_path,
                },
                signal_layer={
                    "queue_path": pulse_result.queue_path,
                    "study_queue_path": pulse_result.study_queue_path,
                    "experiment_queue_path": pulse_result.experiment_queue_path,
                    "capacity_backlog_path": pulse_result.capacity_backlog_path,
                    "source_registry_path": pulse_result.source_registry_path,
                    "source_coverage_path": pulse_result.source_coverage_path,
                    "source_health_path": pulse_result.source_health_path,
                    "rejected_signals_path": pulse_result.rejected_signals_path,
                    "promotion_manifest_path": pulse_result.promotion_manifest_path,
                    "gap_backlog_path": pulse_result.gap_backlog_path,
                    "canonical_record_count": len(pulse_result.canonical_record_paths),
                    "lab_runtime_path": lab_runtime_path,
                    "fetched_count": pulse_result.fetched_count,
                    "actionable_count": pulse_result.actionable_count,
                    "deferred_count": pulse_result.deferred_count,
                    "study_count": pulse_result.study_count,
                    "rejected_count": pulse_result.rejected_count,
                },
                eval_governance={
                    "eval_registry_path": eval_registry_path,
                    "eval_run_path": eval_run_path,
                    "promotion_decision_path": promotion_decision_path,
                    "canary_state_path": promotion_decision.canary_state_path,
                    "promotion_verdict": promotion_decision.verdict,
                },
                runtime_compute={
                    "compute_profile_path": compute_profile_path,
                    "model_role_registry_path": model_role_registry_path,
                    "serving_policy_path": serving_policy_path,
                    "context_budget_path": context_budget_path,
                    "logical_role_count": len(role_registry),
                    "context_budget_count": len(context_budgets),
                    "server_available": hardware_profile.server_available,
                    "sandbox_mode": hardware_profile.sandbox_mode,
                    "vram_gb": hardware_profile.vram_gb,
                    "max_parallel_jobs": serving_policy.max_parallel_jobs,
                    "lab_runtime_path": lab_runtime_path,
                    "docker_binary_available": lab_runtime.docker_binary_available,
                    "docker_daemon_available": lab_runtime.docker_daemon_available,
                    "docker_image_available": lab_runtime.docker_image_available,
                    "writable_lab_ready": lab_runtime.writable_lab_ready,
                    "lab_runtime_reason": lab_runtime.reason,
                },
            )
            self._notify_workflow_step(
                step_callback,
                "complete",
                "finalize_state",
                detail="Autonomy state persisted successfully.",
                output_artifacts={"autonomy_state": autonomy_state_path},
            )
        except Exception as exc:
            self._notify_workflow_step(
                step_callback,
                "fail",
                "finalize_state",
                message="Final state persistence step failed.",
                error=str(exc),
            )
            raise
        return AutonomyCycleResult(
            run_id=run_id,
            profile=profile,
            ready_scenarios_before=ready_before,
            ready_scenarios_after=ready_after,
            deferred_upgrades=deferred,
            research_pulse_report_path=pulse_result.report_path,
            research_queue_path=pulse_result.queue_path,
            research_signal_store_path=pulse_result.store_path,
            self_upgrade_report_path=self_upgrade_report_path,
            research_agenda_path=research_agenda_path,
            autonomy_state_path=autonomy_state_path,
            backlog_path=backlog_path,
            final_mode=final_mode,
            system_snapshot_path=audit_result.snapshot_path,
            failure_registry_path=audit_result.failure_registry_path,
            drift_report_path=audit_result.drift_report_path,
            upgrade_candidates_path=audit_result.upgrade_candidates_path,
            self_model_inventory_path=audit_result.self_model_inventory_path,
            self_model_route_index_path=audit_result.self_model_route_index_path,
            self_model_state_schema_path=audit_result.self_model_state_schema_path,
            self_model_manifest_path=audit_result.self_model_manifest_path,
            self_brain_export_manifest_path=audit_result.self_brain_export_manifest_path,
            method_registry_path=method_registry_result.registry_path,
            experiment_specs_path=method_registry_result.experiment_specs_path,
            study_queue_path=pulse_result.study_queue_path,
            experiment_queue_path=pulse_result.experiment_queue_path,
            capacity_backlog_path=pulse_result.capacity_backlog_path,
            source_registry_path=pulse_result.source_registry_path,
            source_coverage_path=pulse_result.source_coverage_path,
            source_health_path=pulse_result.source_health_path,
            rejected_signals_path=pulse_result.rejected_signals_path,
            world_promotion_manifest_path=pulse_result.promotion_manifest_path,
            knowledge_gap_backlog_path=pulse_result.gap_backlog_path,
            lab_runtime_path=lab_runtime_path,
            eval_registry_path=eval_registry_path,
            eval_run_path=eval_run_path,
            promotion_decision_path=promotion_decision_path,
            compute_profile_path=compute_profile_path,
            model_role_registry_path=model_role_registry_path,
            serving_policy_path=serving_policy_path,
            context_budget_path=context_budget_path,
        )

    def _notify_workflow_step(
        self,
        callback: Callable[[str, str, dict[str, Any]], None] | None,
        event: str,
        step_id: str,
        **payload: Any,
    ) -> None:
        if callback is None:
            return
        callback(event, step_id, payload)

    def _assess_profile(self, lab_runtime=None) -> PhysicalProfile:
        if lab_runtime is None:
            lab_runtime, _ = LabRuntimeInspector().inspect(
                requested_mode=self.settings.lab_sandbox_mode,
                docker_image=self.settings.lab_docker_image,
            )
        roles = get_model_roles()
        sandbox_mode = lab_runtime.effective_mode
        return PhysicalProfile(
            server_available=self.client.server_available(),
            reasoning_model=roles["reasoning"],
            coder_model=roles["coder"],
            fast_model=roles["fast"],
            intent_model=roles["intent"],
            reasoning_billions=self._parse_model_billions(roles["reasoning"]),
            coder_billions=self._parse_model_billions(roles["coder"]),
            sandbox_mode=sandbox_mode,
            docker_ready=bool(getattr(lab_runtime, "writable_lab_ready", False)),
            lab_runtime_reason=str(getattr(lab_runtime, "reason", "") or ""),
            docker_binary_available=bool(getattr(lab_runtime, "docker_binary_available", False)),
            docker_daemon_available=bool(getattr(lab_runtime, "docker_daemon_available", False)),
            docker_image_available=bool(getattr(lab_runtime, "docker_image_available", False)),
        )

    def _detect_ready_scenarios(self) -> list[str]:
        root = self.settings.root_dir
        return [scenario.scenario_id for scenario in SCENARIOS if scenario.detect(root)]

    def _build_deferred_upgrades(self, profile: PhysicalProfile) -> list[DeferredUpgrade]:
        deferred: list[DeferredUpgrade] = []
        if not profile.docker_ready:
            requires = ["Docker-enabled LAB sandbox", "Writable isolated container workspace"]
            if not profile.docker_binary_available:
                requires = ["Docker CLI installed", "Docker daemon available", "Writable isolated container workspace"]
            elif not profile.docker_image_available:
                requires = ["JARVIS LAB docker image built locally", "Writable isolated container workspace"]
            deferred.append(
                DeferredUpgrade(
                    upgrade_id="dockerized_mutation_lab",
                    title="Writable isolated mutation lab",
                    blocked_by="runtime_environment",
                    requires=requires,
                    rationale=(
                        "Full self-rewriting experiments should happen in a writable containerized lab, "
                        f"not the current '{profile.sandbox_mode}' mode. Runtime detail: {profile.lab_runtime_reason or 'docker unavailable'}."
                    ),
                )
            )
        if profile.reasoning_billions < 8.0 and not self._is_remote_cloud_model(profile.reasoning_model):
            deferred.append(
                DeferredUpgrade(
                    upgrade_id="larger_reasoning_model",
                    title="Higher-capacity reasoning model for repo-scale planning",
                    blocked_by="model_capacity",
                    requires=["Stronger reasoning model", "Additional VRAM or remote inference capacity"],
                    rationale=f"Current reasoning model '{profile.reasoning_model}' is estimated at {profile.reasoning_billions:g}B, which is below the threshold for broad architectural self-refactoring.",
                )
            )
        if profile.coder_billions < 32.0 and not self._is_remote_cloud_model(profile.coder_model):
            deferred.append(
                DeferredUpgrade(
                    upgrade_id="larger_coder_model",
                    title="Higher-capacity coder model for large autonomous refactors",
                    blocked_by="model_capacity",
                    requires=["Coder model >= 32B", "Additional VRAM or remote inference capacity"],
                    rationale=f"Current coder model '{profile.coder_model}' is estimated at {profile.coder_billions:g}B, which is suitable for bounded edits but not for large multi-file autonomous rewrites.",
                )
            )
        if not profile.server_available:
            deferred.append(
                DeferredUpgrade(
                    upgrade_id="reliable_local_model_runtime",
                    title="Reliable local model runtime availability",
                    blocked_by="runtime_availability",
                    requires=["Healthy local model server", "Stable model warmup and generation path"],
                    rationale="Self-upgrade and long-horizon study both depend on the local model runtime being reliably available.",
                )
            )
        return deferred

    def _write_backlog(self, run_id: str, profile: PhysicalProfile, deferred: list[DeferredUpgrade]) -> str:
        path = self.settings.outputs_dir / f"deferred_upgrade_backlog_{run_id}.md"
        lines = [
            "# Deferred Upgrade Backlog",
            "",
            f"- Generated at: `{datetime.now(timezone.utc).isoformat()}`",
            f"- Reasoning model: `{profile.reasoning_model}` ({self._format_capacity_estimate(profile.reasoning_model, profile.reasoning_billions)})",
            f"- Coder model: `{profile.coder_model}` ({self._format_capacity_estimate(profile.coder_model, profile.coder_billions)})",
            f"- Sandbox mode: `{profile.sandbox_mode}`",
            f"- Local model server available: `{profile.server_available}`",
            "",
        ]
        if not deferred:
            lines.append("No deferred upgrades were identified.")
        else:
            for item in deferred:
                lines.extend(
                    [
                        f"## {item.title}",
                        "",
                        f"- Upgrade ID: `{item.upgrade_id}`",
                        f"- Blocked by: `{item.blocked_by}`",
                        f"- Requires: {', '.join(item.requires)}",
                        f"- Rationale: {item.rationale}",
                        "",
                    ]
                )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _build_research_agenda(self, goals: list[str], backlog_path: str) -> ResearchAgenda:
        focus = [goal.strip() for goal in goals if goal.strip()]
        if not focus:
            focus = ["AI", "Marketing", "Toan hoc"]
        return ResearchAgenda(
            mode="research",
            goals=focus,
            focus_areas=focus,
            reason="No further safe self-upgrades remain within the current physical ceiling.",
            backlog_path=backlog_path,
        )

    def _write_research_agenda(self, run_id: str, agenda: ResearchAgenda) -> str:
        path = self.settings.outputs_dir / f"research_agenda_{run_id}.md"
        lines = [
            "# Research Agenda",
            "",
            f"- Mode: `{agenda.mode}`",
            f"- Reason: {agenda.reason}",
            f"- Deferred backlog: `{agenda.backlog_path}`",
            "",
            "## Focus Areas",
            "",
        ]
        for goal in agenda.focus_areas:
            lines.append(f"- {goal}")
        lines.extend(
            [
                "",
                "## Operating Rule",
                "",
                "Continue learning and collecting knowledge in these domains until new physical capacity or runtime capability unlocks additional safe self-upgrades.",
                "",
            ]
        )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _write_state(
        self,
        *,
        run_id: str,
        profile: PhysicalProfile,
        ready_before: list[str],
        ready_after: list[str],
        deferred: list[DeferredUpgrade],
        final_mode: str,
        research_pulse_report_path: str | None,
        research_queue_path: str | None,
        research_signal_store_path: str | None,
        self_upgrade_report_path: str | None,
        research_agenda_path: str | None,
        backlog_path: str,
        self_layer: dict[str, Any] | None = None,
        research_layer: dict[str, Any] | None = None,
        signal_layer: dict[str, Any] | None = None,
        eval_governance: dict[str, Any] | None = None,
        runtime_compute: dict[str, Any] | None = None,
        path: Path | None = None,
    ) -> str:
        path = path or (self.settings.state_dir / "autonomy_state.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "run_id": run_id,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "final_mode": final_mode,
            "profile": asdict(profile),
            "ready_scenarios_before": ready_before,
            "ready_scenarios_after": ready_after,
            "deferred_upgrades": [asdict(item) for item in deferred],
            "research_pulse_report_path": research_pulse_report_path,
            "research_queue_path": research_queue_path,
            "research_signal_store_path": research_signal_store_path,
            "self_upgrade_report_path": self_upgrade_report_path,
            "research_agenda_path": research_agenda_path,
            "backlog_path": backlog_path,
            "layers": {
                "self": self_layer or {},
                "research": research_layer or {},
                "signal": signal_layer or {},
                "eval_governance": eval_governance or {},
                "runtime_compute": runtime_compute or {},
            },
        }
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    def _build_upgrade_goal(self, goals: list[str], ready_scenarios: list[str], opportunities: list) -> str:
        joined_goals = ", ".join(goal for goal in goals if goal.strip()) or "general system improvement"
        joined_scenarios = ", ".join(ready_scenarios)
        queued_titles = ", ".join(
            item.title
            for item in opportunities
            if getattr(item, "action", "") == "queue_experiment"
        ) or "none"
        return (
            "Select one low-risk self-improvement from the currently ready scenario set, "
            "validate it in an isolated clone, and promote it only if baseline and candidate tests justify the change. "
            f"Strategic goals: {joined_goals}. Ready scenarios: {joined_scenarios}. "
            f"External research signals ready for experimentation: {queued_titles}."
        )

    def _parse_model_billions(self, model_name: str) -> float:
        match = MODEL_SIZE_RE.search(model_name)
        if not match:
            return 0.0
        return float(match.group(1))

    def _is_remote_cloud_model(self, model_name: str) -> bool:
        return str(model_name).strip().lower().endswith(":cloud")

    def _format_capacity_estimate(self, model_name: str, billions: float) -> str:
        if billions > 0:
            return f"{billions:g}B estimated"
        if self._is_remote_cloud_model(model_name):
            return "remote cloud capacity"
        return "unknown capacity"
