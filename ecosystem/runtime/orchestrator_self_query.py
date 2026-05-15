"""Self-model query routing, model picking, and reasoning escalation (G2 split from orchestrator)."""

from __future__ import annotations

from typing import Any

from ecosystem.kernel.intent import IntentDecision
from ecosystem.runtime.kernel_router import (
    _latest_assistant_message,
    _latest_substantive_user_message,
    _looks_like_contextual_reply,
    _looks_like_terminal_bench_task,
    _normalize_for_control,
    _normalize_for_match,
)
from ecosystem.runtime.orchestrator_markers import (
    CAUSAL_DIAGNOSIS_MARKERS,
    CORE_RUNTIME_MARKERS,
    SELF_AUDIT_MARKERS,
    SELF_UNDERSTANDING_PHRASES,
    STRATEGIC_REASONING_MARKERS,
)


def _looks_like_self_understanding_query(message: str) -> bool:
    normalized = _normalize_for_match(message)
    return any(phrase in normalized for phrase in SELF_UNDERSTANDING_PHRASES)


def _direct_self_query_response(self_query) -> str | None:
    if not getattr(self_query, "activated", False):
        return None
    facts = list(getattr(self_query, "facts", []) or [])
    if not facts:
        return None

    if self_query.query_type == "implementation_query":
        route_fact = next((fact for fact in facts if fact.get("artifact") == "route"), None)
        if route_fact:
            methods = ", ".join(route_fact.get("methods", [])) or "unknown"
            return (
                f"`{route_fact.get('path')}` nam o `{route_fact.get('owner_path')}:{route_fact.get('line')}`, "
                f"handler `{route_fact.get('handler')}`, methods `{methods}`. "
                "Nhan su that: `verified_from_code`."
            )
        module_fact = next((fact for fact in facts if fact.get("artifact") == "python_module"), None)
        if module_fact:
            symbol_summary = _format_symbol_summary(module_fact.get("symbols", []))
            if module_fact.get("path") == "ecosystem/kernel/intent/routing.py":
                return (
                    "`IntentRouter` logic hien nam trong `ecosystem/kernel/intent/routing.py`; "
                    "cac phrase/config route nhanh nam trong `ecosystem/kernel/constants.py`, "
                    "va model role `intent_router` duoc doc tu `ecosystem/config/settings.py`. "
                    "Router intent chuan hoa 5 mode: `chat`, `research`, `plan`, `execute`, `causal`. "
                    f"Symbols chinh: {symbol_summary}. "
                    "Nhan su that: `verified_from_code`."
                )
            return (
                f"`{module_fact.get('path')}` dang ton tai trong inventory, "
                f"module id `{module_fact.get('module_id')}`, lane `{module_fact.get('live_lane')}`. "
                f"Symbols chinh: {symbol_summary}. "
                "Nhan su that: `verified_from_code`."
            )
        file_fact = next((fact for fact in facts if fact.get("artifact") in {"script", "static_page"}), None)
        if file_fact:
            return (
                f"`{file_fact.get('path')}` dang ton tai trong filesystem inventory. "
                "Nhan su that: `verified_from_code`."
            )

    if self_query.query_type == "runtime_state_query":
        state_fact = next((fact for fact in facts if fact.get("artifact") == "state"), None)
        if state_fact:
            selected = state_fact.get("selected_values") or "khong co tom tat"
            return (
                f"`{state_fact.get('file')}` hien cho thay: {selected}. "
                "Nhan su that: `verified_from_runtime_state`."
            )

    if self_query.query_type == "incident_query":
        incident_fact = next(
            (
                fact
                for fact in facts
                if fact.get("artifact") in {"graph_incident", "trace_replay"}
            ),
            None,
        )
        if incident_fact:
            return (
                f"Trace gan nhat cho thay node `{incident_fact.get('root_node')}` "
                f"va dependency nghi van la `{incident_fact.get('suspected_dependency')}`. "
                f"Chi tiet: {incident_fact.get('root_message')}. "
                "Nhan su that: `inferred_from_graph_or_trace`."
            )

    if self_query.query_type == "topology_query":
        visibility_fact = next((fact for fact in facts if fact.get("artifact") == "self_visibility"), None)
        if visibility_fact:
            capabilities = "; ".join(visibility_fact.get("capabilities", [])) or "self-model inventory"
            limits = "; ".join(visibility_fact.get("limits", [])) or "bounded by configured tools and allowed paths"
            return (
                "Co, nhung theo nghia bounded self-model, khong phai nhin truc tiep toan bo may tinh. "
                "JARVIS co the nhin he thong cua minh qua "
                f"`{visibility_fact.get('inventory_path')}`, `{visibility_fact.get('route_index_path')}`, "
                f"`{visibility_fact.get('state_schema_path')}`, `{visibility_fact.get('incident_store_path')}`, "
                f"va `{visibility_fact.get('trace_replay_path')}`. "
                f"Kha nang hien co: {capabilities}. "
                f"Gioi han: {limits}. "
                "Viec dung repo graph/trace_id la kha dung khi cac artifact trace/runtime da duoc ghi. "
                "Nhan su that: `inferred_from_graph_or_trace` + `verified_from_code`."
            )
        lane_fact = next((fact for fact in facts if fact.get("artifact") == "lane_summary"), None)
        module_facts = [fact for fact in facts if fact.get("artifact") == "python_module"]
        if lane_fact or module_facts:
            lane_items = lane_fact.get("items", {}) if lane_fact else {}
            lane_summary = ", ".join(f"{lane}={count}" for lane, count in sorted(lane_items.items())) or "khong co lane summary"
            modules = "; ".join(
                f"`{fact.get('path')}` lane `{fact.get('live_lane')}`"
                for fact in module_facts[:4]
            ) or "khong co module match truc tiep"
            return (
                "Kien truc memory cua JARVIS duoc suy ra tu self-model inventory/topology: "
                f"lane summary `{lane_summary}`. "
                f"Module lien quan: {modules}. "
                "Cac thanh phan memory chinh gom history/session memory, knowledge retrieval, "
                "navigation memory, strategy memory, external/local knowledge libraries, va graph/self-model context. "
                "Nhan su that: `inferred_from_graph_or_trace` + `verified_from_code`."
            )

    return None


def _self_query_should_override(self_query) -> bool:
    if not getattr(self_query, "activated", False):
        return False
    if getattr(self_query, "claim_label", "") == "unknown_needs_inspection":
        return False
    facts = list(getattr(self_query, "facts", []) or [])
    if not facts:
        return False
    return getattr(self_query, "query_type", "") in {
        "implementation_query",
        "runtime_state_query",
        "incident_query",
        "topology_query",
    }


def _format_symbol_summary(symbols: list[dict[str, Any]]) -> str:
    if not symbols:
        return "`none`"
    parts: list[str] = []
    for symbol in symbols[:8]:
        name = str(symbol.get("name") or "").strip()
        kind = str(symbol.get("kind") or "").strip()
        line = symbol.get("lineno")
        if not name:
            continue
        parts.append(f"`{name}`({kind or 'symbol'}@{line or '?'})")
    return ", ".join(parts) if parts else "`none`"


def _intent_from_self_query(message: str, self_query) -> IntentDecision:
    query_type = getattr(self_query, "query_type", "self_query") or "self_query"
    answer_model = "reasoning" if query_type in {"topology_query", "incident_query", "documentation_query"} else "fast"
    return IntentDecision(
        mode="causal" if query_type == "incident_query" else "chat",
        intent=query_type,
        complexity="medium" if answer_model == "reasoning" else "low",
        needs_knowledge=query_type == "documentation_query",
        needs_execution=False,
        refined_query=message,
        answer_model=answer_model,
        confidence=max(float(getattr(self_query, "confidence", 0.0) or 0.0), 0.9),
    )


def _pick_response_model(intent: IntentDecision, self_query, models: dict[str, str]) -> str:
    if intent.mode in {"plan", "execute", "causal"}:
        return models["reasoning"]
    if getattr(self_query, "activated", False) and getattr(self_query, "query_type", "") in {
        "topology_query",
        "incident_query",
    }:
        return models["reasoning"]
    if intent.mode == "chat" and not intent.needs_knowledge and intent.complexity != "high":
        return models["fast"]
    return models["fast"] if intent.answer_model == "fast" else models["reasoning"]


def _pick_chat_response_model(
    *,
    message: str,
    intent: IntentDecision,
    self_query,
    prior_context: str,
    models: dict[str, str],
) -> str:
    baseline = _pick_response_model(intent, self_query, models)
    if baseline == models["reasoning"]:
        return baseline
    normalized = _normalize_for_match(message)
    if (
        intent.mode == "chat"
        and not intent.needs_knowledge
        and intent.complexity == "low"
        and not _looks_like_contextual_reply(message)
        and "tiep" not in normalized
        and "continue" not in normalized
        and len(normalized) <= 40
        and len(message.strip()) <= 60
    ):
        return baseline
    if prior_context.strip():
        return models["reasoning"]
    if len(normalized) > 40 or len(message.strip()) > 60:
        return models["reasoning"]
    return baseline


def _should_escalate_reasoning(
    *,
    message: str,
    intent: IntentDecision,
    control_mode: str,
    prior_turns: list[dict[str, Any]],
    self_query,
    direct_self_response: str | None = None,
) -> dict[str, Any]:
    normalized = _normalize_for_control(message)
    normalized_match = _normalize_for_match(message)
    prior_user = _latest_substantive_user_message(prior_turns)
    recent_assistant = _latest_assistant_message(prior_turns)

    contract: dict[str, Any] = {
        "should_escalate": False,
        "reason": "not_needed",
        "priority": "low",
        "target_role": "planner_reasoner",
        "advisory_only": True,
    }

    if direct_self_response:
        return contract

    if _looks_like_terminal_bench_task(message):
        return contract

    def activate(reason: str, priority: str = "medium", target_role: str = "planner_reasoner") -> dict[str, Any]:
        contract.update(
            {
                "should_escalate": True,
                "reason": reason,
                "priority": priority,
                "target_role": target_role,
                "advisory_only": True,
            }
        )
        return contract

    if control_mode == "critical" and any(marker in normalized for marker in CORE_RUNTIME_MARKERS):
        return activate("high_stakes_execution_planning", "high")

    if intent.mode == "causal" or any(marker in normalized_match for marker in CAUSAL_DIAGNOSIS_MARKERS):
        return activate("causal_diagnosis", "high", "critic")

    if intent.mode == "plan" and any(marker in normalized for marker in STRATEGIC_REASONING_MARKERS):
        return activate("strategic_reasoning", "high")

    if intent.complexity == "high" and any(marker in normalized for marker in STRATEGIC_REASONING_MARKERS):
        return activate("strategic_reasoning", "high")

    if any(marker in normalized_match for marker in SELF_AUDIT_MARKERS) or (
        _looks_like_self_understanding_query(message) and intent.complexity == "high"
    ):
        return activate("self_audit_synthesis", "medium")

    if _looks_like_contextual_reply(message) and (prior_user or recent_assistant):
        return activate("ambiguous_contextual_reply", "medium", "judge")

    if getattr(self_query, "activated", False) and getattr(self_query, "query_type", "") in {
        "incident_query",
        "topology_query",
    }:
        return activate("self_model_grounded_synthesis", "medium", "critic")

    return contract
