"""Reasoning escalation context bundle and advisory merge helpers (G2 split from orchestrator)."""

from __future__ import annotations

from typing import Any

from ecosystem.kernel.intent import IntentDecision
from ecosystem.runtime.kernel_router import _latest_assistant_message, _latest_substantive_user_message
from ecosystem.runtime.orchestrator_prompt_utils import _merge_context


def _build_reasoning_context_bundle(
    *,
    message: str,
    intent: IntentDecision,
    control: dict[str, Any],
    prior_turns: list[dict[str, Any]],
    self_query,
    graph_context: str,
    retrieval_query: str,
) -> str:
    parts = [
        f"current_user_message: {message}",
        f"intent: {intent.intent}",
        f"mode: {intent.mode}",
        f"complexity: {intent.complexity}",
        f"control_mode: {control.get('control_mode')}",
        f"action: {control.get('action')}",
        f"retrieval_query: {retrieval_query}",
    ]
    prior_user = _latest_substantive_user_message(prior_turns)
    recent_assistant = _latest_assistant_message(prior_turns)
    if prior_user:
        parts.append(f"last_substantive_user_request: {prior_user}")
    if recent_assistant:
        parts.append(f"recent_assistant_message: {recent_assistant[:1200]}")
    if getattr(self_query, "activated", False):
        parts.append(f"self_query_type: {self_query.query_type}")
        parts.append(f"self_query_claim: {self_query.claim_label}")
        if getattr(self_query, "context", ""):
            parts.append("[SELF_QUERY_CONTEXT]\n" + str(self_query.context)[:1800])
    if graph_context.strip():
        parts.append("[GRAPH_CONTEXT]\n" + graph_context[:1800])
    return "\n".join(parts)


def _merge_reasoning_advisory(system_prompt: str, advisory_result: dict[str, Any]) -> str:
    if not advisory_result.get("used") or not advisory_result.get("advisory"):
        return system_prompt
    advisory = advisory_result["advisory"]
    lines = [
        "[DEEP_REASONING_ADVISORY]",
        "Advisory-only context. Use it to improve the final answer, but do not change control_mode or execute actions.",
        f"summary={advisory.get('summary')}",
    ]
    findings = advisory.get("findings") or []
    if findings:
        lines.append("findings=" + " | ".join(str(item) for item in findings[:6]))
    if advisory.get("recommended_next_step"):
        lines.append(f"recommended_next_step={advisory.get('recommended_next_step')}")
    if advisory.get("answer_style"):
        lines.append(f"answer_style={advisory.get('answer_style')}")
    return _merge_context(system_prompt, "\n".join(lines))


def _append_gate_advisory(content: str, advisory_result: dict[str, Any]) -> str:
    if not advisory_result.get("used") or not advisory_result.get("advisory"):
        return content
    advisory = advisory_result["advisory"]
    summary = str(advisory.get("summary") or "").strip()
    next_step = str(advisory.get("recommended_next_step") or "").strip()
    additions = []
    if summary:
        additions.append(f"Phan tich bo sung: {summary}")
    if next_step:
        additions.append(f"Buoc an toan tiep theo: {next_step}")
    if not additions:
        return content
    return _merge_context(content, "\n".join(additions))


def _merge_self_context(*parts: str) -> str:
    chunks = [str(part).strip() for part in parts if str(part or "").strip()]
    return "\n\n".join(chunks)
