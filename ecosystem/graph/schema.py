from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class GraphNode:
    node_id: str
    label: str
    category: str
    dependencies: tuple[str, ...] = ()


@dataclass(frozen=True)
class GraphEdge:
    source: str
    target: str
    label: str = ""


@dataclass(frozen=True)
class FlowDefinition:
    flow_id: str
    label: str
    nodes: tuple[GraphNode, ...]
    edges: tuple[GraphEdge, ...]
    step_map: dict[str, str]

    def as_payload(self) -> dict:
        return {
            "flow_id": self.flow_id,
            "label": self.label,
            "nodes": [asdict(node) for node in self.nodes],
            "edges": [asdict(edge) for edge in self.edges],
            "step_map": dict(self.step_map),
        }


CHAT_FLOW = FlowDefinition(
    flow_id="chat",
    label="Chat Flow",
    nodes=(
        GraphNode("request", "User Request", "entry"),
        GraphNode("analysis", "Intent Analysis", "routing", ("intent_router", "session_history")),
        GraphNode("recovery", "Knowledge Recovery", "knowledge", ("knowledge_base", "graph_context")),
        GraphNode("reasoning", "Reasoning / Response", "core", ("ollama_server", "reasoning_model")),
        GraphNode("response", "Assistant Response", "output", ("session_history",)),
    ),
    edges=(
        GraphEdge("request", "analysis"),
        GraphEdge("analysis", "recovery", "needs_knowledge"),
        GraphEdge("analysis", "reasoning"),
        GraphEdge("recovery", "reasoning"),
        GraphEdge("reasoning", "response"),
    ),
    step_map={
        "ANALYSIS": "analysis",
        "RECOVERY": "recovery",
        "REASONING": "reasoning",
        "DONE": "response",
    },
)


RESEARCH_FLOW = FlowDefinition(
    flow_id="research_lab",
    label="Research / Lab Flow",
    nodes=(
        GraphNode("request", "User Request", "entry"),
        GraphNode("analysis", "Intent Analysis", "routing", ("intent_router", "session_history")),
        GraphNode("recovery", "Knowledge Recovery", "knowledge", ("knowledge_base", "graph_context")),
        GraphNode("lab_runtime", "LAB Runtime", "runtime", ("docker_daemon", "sandbox_policy")),
        GraphNode("hypothesis", "Hypothesis Design", "research", ("reasoning_model", "strategy_memory")),
        GraphNode("code", "Code Generation", "upgrade", ("coder_model", "repo_workspace")),
        GraphNode("execute", "Sandbox Execution", "execution", ("sandbox_runner", "docker_daemon")),
        GraphNode("judge", "Judgement / Critic", "evaluation", ("judge_model", "execution_result")),
        GraphNode("evaluation", "Evaluation Result", "evaluation", ("eval_registry", "strategy_memory")),
        GraphNode("response", "Assistant Response", "output", ("session_history",)),
    ),
    edges=(
        GraphEdge("request", "analysis"),
        GraphEdge("analysis", "recovery", "needs_knowledge"),
        GraphEdge("analysis", "lab_runtime"),
        GraphEdge("recovery", "lab_runtime"),
        GraphEdge("lab_runtime", "hypothesis"),
        GraphEdge("hypothesis", "code"),
        GraphEdge("code", "execute"),
        GraphEdge("execute", "judge"),
        GraphEdge("judge", "evaluation"),
        GraphEdge("evaluation", "response"),
    ),
    step_map={
        "ANALYSIS": "analysis",
        "RECOVERY": "recovery",
        "LAB_RUNTIME_STATUS": "lab_runtime",
        "LAB_START": "hypothesis",
        "HYPOTHESIS": "hypothesis",
        "REVISE": "hypothesis",
        "CODE": "code",
        "EXECUTE": "execute",
        "JUDGE": "judge",
        "CRITIC": "judge",
        "EVALUATION": "evaluation",
        "STOP": "response",
        "DONE": "response",
    },
)


AUTONOMY_FLOW = FlowDefinition(
    flow_id="autonomy",
    label="Autonomy Cycle",
    nodes=(
        GraphNode("scheduler", "Scheduler Trigger", "entry", ("runtime_scheduler",)),
        GraphNode("preflight", "Runtime Preflight", "runtime", ("ollama_server", "docker_daemon", "state_store")),
        GraphNode("runtime_compute", "Runtime Compute", "runtime", ("serving_policy", "model_registry")),
        GraphNode("research_pulse", "Research Pulse", "research", ("network_sources", "source_registry")),
        GraphNode("method_registry", "Method Registry", "research", ("method_registry_store", "research_queue")),
        GraphNode("self_audit", "Self Audit", "autonomy", ("self_audit_store", "autonomy_state")),
        GraphNode("governance", "Eval / Governance", "evaluation", ("eval_registry", "promotion_gate")),
        GraphNode("watchdog", "Watchdog", "runtime", ("runtime_watchdog", "runtime_service")),
        GraphNode("complete", "Cycle Complete", "output", ("autonomy_state",)),
    ),
    edges=(
        GraphEdge("scheduler", "preflight"),
        GraphEdge("preflight", "runtime_compute"),
        GraphEdge("runtime_compute", "research_pulse"),
        GraphEdge("research_pulse", "method_registry"),
        GraphEdge("method_registry", "self_audit"),
        GraphEdge("self_audit", "governance"),
        GraphEdge("governance", "complete"),
        GraphEdge("preflight", "watchdog", "degraded"),
        GraphEdge("runtime_compute", "watchdog", "degraded"),
        GraphEdge("self_audit", "watchdog", "interrupted"),
    ),
    step_map={
        "AUTONOMOUS": "scheduler",
        "RUNTIME_PREFLIGHT": "preflight",
        "RUNTIME_COMPUTE_PROFILE": "runtime_compute",
        "RESEARCH_PULSE": "research_pulse",
        "METHOD_REGISTRY": "method_registry",
        "SELF_AUDIT": "self_audit",
        "WATCHDOG_ALERT": "watchdog",
        "EVAL_GOVERNANCE": "governance",
        "AUTONOMY_RESEARCH_MODE": "governance",
        "AUTONOMY_SELF_UPGRADE": "governance",
        "SELF_UPGRADE_PROMOTION": "governance",
        "DONE": "complete",
        "STOP": "complete",
    },
)


GENERIC_FLOW = FlowDefinition(
    flow_id="generic",
    label="Generic Request Flow",
    nodes=(
        GraphNode("request", "User Request", "entry"),
        GraphNode("analysis", "Intent Analysis", "routing", ("intent_router", "session_history")),
        GraphNode("processing", "Processing", "core", ("ollama_server", "reasoning_model")),
        GraphNode("response", "Response", "output", ("session_history",)),
    ),
    edges=(
        GraphEdge("request", "analysis"),
        GraphEdge("analysis", "processing"),
        GraphEdge("processing", "response"),
    ),
    step_map={
        "ANALYSIS": "analysis",
        "RECOVERY": "processing",
        "REASONING": "processing",
        "DONE": "response",
    },
)


FLOW_DEFINITIONS = {
    CHAT_FLOW.flow_id: CHAT_FLOW,
    RESEARCH_FLOW.flow_id: RESEARCH_FLOW,
    AUTONOMY_FLOW.flow_id: AUTONOMY_FLOW,
    GENERIC_FLOW.flow_id: GENERIC_FLOW,
}


def get_flow_definition(flow_id: str | None) -> FlowDefinition:
    if flow_id and flow_id in FLOW_DEFINITIONS:
        return FLOW_DEFINITIONS[flow_id]
    return GENERIC_FLOW
