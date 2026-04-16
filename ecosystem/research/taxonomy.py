from __future__ import annotations

METHOD_TAXONOMY: dict[str, tuple[str, ...]] = {
    "math_foundation": ("optimization", "probability", "information_theory", "rl", "bandits", "causality"),
    "model_architecture": ("transformer", "attention_variants", "state_space_models", "mixture_of_experts", "multimodal_stacks", "memory_augmented_architectures"),
    "training_and_alignment": ("pretraining", "post_training", "rlhf_rlaif", "distillation", "synthetic_data", "self_improvement_loops"),
    "inference_and_serving": ("long_context_strategies", "caching", "speculative_decoding", "batching", "quantization", "expert_parallel_serving"),
    "agent_architecture": ("single_agent_loops", "planner_executor", "critic_judge", "multi_agent", "memory_management", "tool_routing", "world_model_reasoning"),
    "retrieval_and_memory": ("rag", "graph_memory", "episodic_memory", "semantic_memory", "working_memory"),
    "evaluation_and_safety": ("capability_eval", "regression_eval", "sandboxing", "policy_guardrails", "human_calibration"),
    "protocols_and_interop": ("mcp", "a2a", "tool_schemas", "agent_identity"),
}

CATEGORY_HINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("evaluation_and_safety/regression_eval", ("eval", "evaluation", "benchmark", "safety", "regression", "grader")),
    ("protocols_and_interop/mcp", ("mcp", "a2a", "protocol", "interop", "schema")),
    ("inference_and_serving/speculative_decoding", ("speculative", "decoding", "cache", "batch", "quantization", "serving")),
    ("retrieval_and_memory/rag", ("rag", "retrieval", "memory", "graph", "episodic", "semantic")),
    ("agent_architecture/planner_executor", ("agent", "planner", "executor", "tool", "multi-agent", "critic", "judge")),
    ("model_architecture/mixture_of_experts", ("moe", "transformer", "attention", "state space", "multimodal")),
    ("training_and_alignment/self_improvement_loops", ("alignment", "distillation", "synthetic", "rlhf", "post-training")),
    ("math_foundation/optimization", ("math", "causal", "optimization", "probability", "information theory")),
)


def flatten_taxonomy() -> list[str]:
    return [f"{group}/{item}" for group, items in METHOD_TAXONOMY.items() for item in items]


def classify_method(text: str) -> str:
    lowered = (text or "").lower()
    for category, hints in CATEGORY_HINTS:
        if any(hint in lowered for hint in hints):
            return category
    return "agent_architecture/single_agent_loops"
