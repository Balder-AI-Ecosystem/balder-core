from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EcosystemTaxonomyEntry:
    module_id: str
    ecosystem_layer: str
    domain_module: str
    components: tuple[str, ...] = ()
    architecture_path: str = ""


ECOSYSTEM_LAYERS: tuple[dict[str, str], ...] = (
    {"id": "kernel", "label": "Kernel", "description": "Core turn orchestration and execution handoff."},
    {"id": "domain", "label": "Domain Modules", "description": "User-facing capability domains."},
    {"id": "intelligence", "label": "Intelligence Layer", "description": "Models, reasoning, self-model, and graph intelligence."},
    {"id": "governance", "label": "Governance Layer", "description": "Tool contracts, policy, privacy, and audit boundaries."},
    {"id": "evaluation", "label": "Evaluation Layer", "description": "Regression, readiness, benchmark, and observability feedback."},
    {"id": "runtime_surface", "label": "Runtime Surface", "description": "API, dashboard, static fixtures, and configuration surfaces."},
)


DEFAULT_ECOSYSTEM_TAXONOMY: dict[str, EcosystemTaxonomyEntry] = {
    "orchestrator_kernel": EcosystemTaxonomyEntry(
        module_id="orchestrator_kernel",
        ecosystem_layer="kernel",
        domain_module="orchestrator",
        components=("turn_router", "intent_router", "control_gate", "pending_action_manager", "execution_handoff"),
        architecture_path="ecosystem.kernel.orchestrator",
    ),
    "cognition_router": EcosystemTaxonomyEntry(
        module_id="cognition_router",
        ecosystem_layer="kernel",
        domain_module="orchestrator",
        components=("intent_analysis", "query_classification", "routing_support"),
        architecture_path="ecosystem.kernel.intent",
    ),
    "memory_knowledge": EcosystemTaxonomyEntry(
        module_id="memory_knowledge",
        ecosystem_layer="domain",
        domain_module="memory",
        components=("chat_history", "knowledge_retrieval", "navigation_memory", "recall"),
        architecture_path="ecosystem.domains.memory",
    ),
    "graph_runtime": EcosystemTaxonomyEntry(
        module_id="graph_runtime",
        ecosystem_layer="intelligence",
        domain_module="knowledge_graph",
        components=("repo_graph", "flow_schema", "scope_resolver", "trace_monitor"),
        architecture_path="ecosystem.intelligence.graph",
    ),
    "self_model": EcosystemTaxonomyEntry(
        module_id="self_model",
        ecosystem_layer="intelligence",
        domain_module="self_model",
        components=("inventory", "profile_builder", "query_router"),
        architecture_path="ecosystem.intelligence.self_model",
    ),
    "llm_serving": EcosystemTaxonomyEntry(
        module_id="llm_serving",
        ecosystem_layer="intelligence",
        domain_module="model_runtime",
        components=("model_roles", "generation_client", "serving_policy", "vision_roles"),
        architecture_path="ecosystem.intelligence.llm_serving",
    ),
    "seaf_agents": EcosystemTaxonomyEntry(
        module_id="seaf_agents",
        ecosystem_layer="intelligence",
        domain_module="agent_roles",
        components=("scientist", "coder", "critic", "judge", "reviewer"),
        architecture_path="ecosystem.intelligence.agents",
    ),
    "office_assistant": EcosystemTaxonomyEntry(
        module_id="office_assistant",
        ecosystem_layer="domain",
        domain_module="office",
        components=("email", "calendar", "drive_docs", "meeting", "reminder", "document_draft"),
        architecture_path="ecosystem.domains.office",
    ),
    "action_router": EcosystemTaxonomyEntry(
        module_id="action_router",
        ecosystem_layer="kernel",
        domain_module="action_router",
        components=("turn_surface_router", "surface_taxonomy", "domain_dispatch"),
        architecture_path="ecosystem.domains.action_router",
    ),
    "desktop_surface": EcosystemTaxonomyEntry(
        module_id="desktop_surface",
        ecosystem_layer="domain",
        domain_module="desktop_control",
        components=("work_router", "entertainment_router", "software_actions"),
        architecture_path="ecosystem.domains.desktop_control",
    ),
    "web_surface": EcosystemTaxonomyEntry(
        module_id="web_surface",
        ecosystem_layer="domain",
        domain_module="web",
        components=("navigation_memory", "browser_session", "site_taxonomy", "bucket_router"),
        architecture_path="ecosystem.domains.web",
    ),
    "browser_automation": EcosystemTaxonomyEntry(
        module_id="browser_automation",
        ecosystem_layer="domain",
        domain_module="desktop_control",
        components=(
            "browser_session",
            "browser_debug",
            "browser_extension",
            "gui_broker",
            "vision_inspector",
            "safety_verifier",
            "compatibility_shim",
        ),
        architecture_path="ecosystem.domains.desktop_control",
    ),
    "execution_lab": EcosystemTaxonomyEntry(
        module_id="execution_lab",
        ecosystem_layer="domain",
        domain_module="execution",
        components=("tool_action_execution", "sandbox_runtime", "lab_goal_runner"),
        architecture_path="ecosystem.skills.execution_lab",
    ),
    "lab_benchmarks": EcosystemTaxonomyEntry(
        module_id="lab_benchmarks",
        ecosystem_layer="evaluation",
        domain_module="evaluation",
        components=("product_readiness", "software_interaction", "terminal_bench", "swe_bench", "tool_registry_benchmark"),
        architecture_path="ecosystem.evaluation_layer.benchmarks",
    ),
    "research_self_evolution": EcosystemTaxonomyEntry(
        module_id="research_self_evolution",
        ecosystem_layer="domain",
        domain_module="evolution",
        components=("research_intake", "autonomy_cycle", "self_audit", "self_upgrade"),
        architecture_path="ecosystem.evolution",
    ),
    "connectors": EcosystemTaxonomyEntry(
        module_id="connectors",
        ecosystem_layer="domain",
        domain_module="connectors",
        components=("google_workspace", "gmail", "drive", "calendar", "zalo_planned"),
        architecture_path="ecosystem.domains.connectors",
    ),
    "channel_gateway": EcosystemTaxonomyEntry(
        module_id="channel_gateway",
        ecosystem_layer="domain",
        domain_module="channels",
        components=("telegram", "telegram_voice_note", "zalo_planned", "chat_transport"),
        architecture_path="ecosystem.domains.channels",
    ),
    "voice_pipeline": EcosystemTaxonomyEntry(
        module_id="voice_pipeline",
        ecosystem_layer="domain",
        domain_module="voice",
        components=("speech_to_text", "text_to_speech", "transcript_memory"),
        architecture_path="ecosystem.domains.voice",
    ),
    "control_plane": EcosystemTaxonomyEntry(
        module_id="control_plane",
        ecosystem_layer="governance",
        domain_module="tool_governance",
        components=("policy_gate", "tool_registry", "promotion_governance", "serving_policy"),
        architecture_path="ecosystem.governance_layer.tool_registry",
    ),
    "contracts_config": EcosystemTaxonomyEntry(
        module_id="contracts_config",
        ecosystem_layer="governance",
        domain_module="contracts_config",
        components=("module_manifest", "runtime_settings", "typed_contracts", "model_config"),
        architecture_path="ecosystem.runtime_surface.config",
    ),
    "observability_evals": EcosystemTaxonomyEntry(
        module_id="observability_evals",
        ecosystem_layer="evaluation",
        domain_module="observability_evals",
        components=("event_logs", "trace_spans", "regression_pack", "readiness_gates", "benchmarks"),
        architecture_path="ecosystem.evaluation_layer.regression",
    ),
    "apps_surface": EcosystemTaxonomyEntry(
        module_id="apps_surface",
        ecosystem_layer="runtime_surface",
        domain_module="runtime_surface",
        components=("fastapi", "dashboard", "repo_graph_ui", "static_fixtures"),
        architecture_path="ecosystem.runtime_surface.api",
    ),
    "hardware_interface": EcosystemTaxonomyEntry(
        module_id="hardware_interface",
        ecosystem_layer="domain",
        domain_module="hardware_interface",
        components=("device_boundary",),
        architecture_path="ecosystem.domains.hardware",
    ),
}


def taxonomy_for_module(module_id: str, *, fallback_layer: str = "domain") -> EcosystemTaxonomyEntry:
    entry = DEFAULT_ECOSYSTEM_TAXONOMY.get(module_id)
    if entry is not None:
        return entry
    return EcosystemTaxonomyEntry(
        module_id=module_id,
        ecosystem_layer=fallback_layer,
        domain_module=module_id,
        components=(),
        architecture_path="",
    )
