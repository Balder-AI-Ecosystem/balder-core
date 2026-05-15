"""System prompt assembly and small string helpers used by the runtime orchestrator.

Separated to slim ``orchestrator.py`` (G2). Self-upgrade scenarios that touch the
language hint or model-error message target this module."""

from __future__ import annotations

from typing import Any


def _build_system_prompt(
    intent_mode: str,
    context: str,
    graph_context: str = "",
    self_context: str = "",
    grounding_contract: str = "",
) -> str:
    base = [
        "You are a local autonomous AI assistant named JARVIS.",
        "IMPORTANT: Always answer in Vietnamese (Tieng Viet) unless the user explicitly asks for another language.",
        "Use concise, direct engineering language. Keep technical terms in English if there is no standard Vietnamese equivalent.",
        "Do not add unnecessary safety disclaimers.",
        "Treat runtime/data/knowledge as the primary working knowledge root.",
        "Treat runtime/data/external_brain as supplementary knowledge and long-term memory.",
        "Use runtime/data/external_brain/graph_system as the relationship and topology map for understanding the system.",
        "If local knowledge and external brain conflict, prefer local knowledge for runtime and project-specific decisions.",
        "Never treat the external brain as a replacement for local knowledge unless the user explicitly asks for that.",
        "Prefer processed knowledge and workflows over raw reference material.",
        "If the answer relies on retrieved context, stay grounded in it and make source priority explicit in the reasoning.",
        "For questions about JARVIS itself, prefer SELF_MODEL_CONTEXT before GRAPH_CONTEXT or docs.",
        "Never claim a file, route, module, script, state file, or runtime status is missing unless SELF_MODEL_CONTEXT explicitly verifies it.",
        "Preserve claim labels exactly when relevant: verified_from_code, verified_from_runtime_state, inferred_from_graph_or_trace, unknown_needs_inspection.",
    ]
    if intent_mode == "plan":
        base.append("Return a practical implementation plan with clear tradeoffs.")
    elif intent_mode == "research":
        base.append("Return a grounded summary with actionable conclusions.")
    elif intent_mode == "execute":
        base.append("If execution is requested, prefer a safe plan unless the caller explicitly confirms execution.")
    elif intent_mode == "causal":
        base.append(
            "When doing causal inference, trace the root causes logic step by step. "
            "Explicitly refer to the system relationships topology."
        )
    else:
        base.append("Answer directly.")

    if context:
        base.append("\n[KNOWLEDGE_CONTEXT]\n" + context)
    if self_context:
        base.append("\n[SELF_MODEL_CONTEXT]\n" + self_context)
    if graph_context:
        base.append("\n[GRAPH_CONTEXT]\n" + graph_context)
    if grounding_contract:
        base.append("\n[ANSWER_GROUNDING_CONTRACT]\n" + grounding_contract)
    return "\n".join(base)


def _merge_context(*parts: str) -> str:
    chunks = [str(part).strip() for part in parts if str(part or "").strip()]
    return "\n\n".join(chunks)


def _format_grounding_contract(payload: dict[str, Any] | None) -> str:
    if not payload:
        return ""
    lines = [
        f"mode={payload.get('mode')}",
        f"confidence={payload.get('confidence')}",
        f"contradiction_detected={payload.get('contradiction_detected')}",
        f"primary_lane={payload.get('primary_lane')}",
    ]
    supporting_sources = payload.get("supporting_sources") or []
    if supporting_sources:
        lines.append("supporting_sources=" + ", ".join(str(item) for item in supporting_sources[:6]))
    rationale = str(payload.get("rationale") or "").strip()
    if rationale:
        lines.append("rationale=" + rationale)
    return "\n".join(lines)


def _format_model_error(exc: Exception) -> str:
    detail = str(exc).strip() or exc.__class__.__name__
    return (
        "Local model request failed or is still loading. "
        f"JARVIS chua nhan duoc phan hoi on dinh tu model cuc bo. Chi tiet: {detail}"
    )
