import asyncio
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ecosystem.cognition.intent import IntentDecision, analyze_intent
from ecosystem.execution import DesktopActionPlan, ExecutionLabModule, ToolActionManager, ToolActionRequest, route_desktop_action
from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles
from ecosystem.graph import GraphResolver
from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_scope, trace_span, update_trace_metadata
from ecosystem.seaf.scientist import ScientistAgent
from ecosystem.seaf.coder import CoderAgent
from ecosystem.seaf.critic import CriticAgent
from ecosystem.seaf.judge import JudgeAgent
from ecosystem.seaf.reviewer import CodeReviewer
from ecosystem.seaf.failure_analyzer import FailureAnalyzer
from ecosystem.memory.history import ChatHistory, chat_history_path
from ecosystem.memory.navigation import NavigationMemory
from ecosystem.memory import MemoryKnowledgeModule
from ecosystem.execution.sandbox import SandboxRunner
from ecosystem.memory.strategy import StrategyMemory
from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_control import AutonomyRunController
from ecosystem.runtime.kernel_coordination import publish_reasoning_coordination
from ecosystem.runtime.kernel_prelude import prepare_turn_preflight, run_self_model_prelude
from ecosystem.runtime.office_turns import try_handle_office_turn
from ecosystem.runtime.kernel_stage_runner import run_analysis_and_reasoning_stage
from ecosystem.runtime.kernel_router import (
    _build_desktop_action_tool_request,
    _build_generation_message,
    _build_turn_note,
    _build_unverified_news_response,
    _control_for_desktop_action,
    _effective_retrieval_query,
    _format_desktop_action_response,
    _format_turn_note,
    _is_confirmation_only,
    _latest_assistant_message,
    _latest_pending_action,
    _latest_substantive_user_message,
    _looks_like_contextual_reply,
    _looks_like_critical_request,
    _looks_like_experiment_request,
    _looks_like_live_news_query,
    _looks_like_terminal_bench_task,
    _normalize_control_decision,
    _normalize_for_control,
    _normalize_for_match,
)
from ecosystem.runtime.service_scheduler import EvolutionScheduler
from ecosystem.runtime.turn_handlers import (
    _finalize_short_circuit_turn,
    finalize_kernel_turn,
    handle_control_gate_response,
    handle_desktop_action_response,
    handle_direct_self_response,
    handle_general_answer_branch,
    handle_lab_execution_branch,
    try_handle_navigation_turn,
)
from ecosystem.self_model import SelfProfileBuilder, SelfQueryRouter


# Initialize Global Singleton for the Heartbeat
_autonomy_controller = AutonomyRunController()
_scheduler = EvolutionScheduler(LLMClient(), controller=_autonomy_controller)
_graph_resolver = GraphResolver()
SELF_UNDERSTANDING_PHRASES = (
    "ban la ai",
    "ban co gi",
    "ban lam duoc gi",
    "ban dang co gi",
    "ban hieu ban than",
    "ban co nhin thay ban than",
    "moi truong ban dang song",
    "he thong ban dang song",
    "kien truc cua ban",
    "ban than ban",
    "javis",
    "jarvis",
)
STRATEGIC_REASONING_MARKERS = (
    "uu tien",
    "nang cap",
    "kien truc",
    "architecture",
    "tradeoff",
    "refactor",
    "so sanh",
    "phuong an",
    "toi uu",
    "roadmap",
)
CAUSAL_DIAGNOSIS_MARKERS = (
    "tai sao",
    "nguyen nhan",
    "root cause",
    "loi logic",
    "hieu sai",
    "sai y dinh",
    "vi sao",
)
SELF_AUDIT_MARKERS = (
    "ban can nang cap gi",
    "ban lam duoc gi",
    "ban dang song",
    "tu danh gia",
    "self audit",
    "self-audit",
    "self awareness",
)
CORE_RUNTIME_MARKERS = (
    "orchestrator",
    "core runtime",
    "runtime",
    "config",
    "safety policy",
    "memory architecture",
    "control gate",
)
DESKTOP_CANCEL_REPLIES = {"khong", "no", "cancel", "huy", "thoi", "stop"}


def get_scheduler():
    return _scheduler


def get_autonomy_controller():
    return _autonomy_controller


def _get_history(settings, session_id: str | None = None) -> ChatHistory:
    return ChatHistory(chat_history_path(Path(settings.runtime_dir) / "state", session_id))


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
        base.append("When doing causal inference, trace the root causes logic step by step. Explicitly refer to the system relationships topology.")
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


def _looks_like_self_understanding_query(message: str) -> bool:
    normalized = _normalize_for_match(message)
    return any(phrase in normalized for phrase in SELF_UNDERSTANDING_PHRASES)


def _latest_desktop_pending_action(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(turns, list):
        return None
    for item in reversed(turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict):
            continue
        pending = meta.get("pending_action")
        if not isinstance(pending, dict):
            continue
        if str(pending.get("control_mode") or "").strip() != "desktop":
            continue
        if str(pending.get("action") or "").strip() != "desktop_tool_confirmation":
            continue
        return dict(pending)
    return None


def _build_desktop_plan_from_pending(pending: dict[str, Any]) -> DesktopActionPlan:
    return DesktopActionPlan(
        matched=True,
        intent=str(pending.get("intent") or "").strip() or "desktop_action",
        adapter_name=str(pending.get("adapter_name") or "").strip() or None,
        action=str(pending.get("tool_action") or "").strip() or None,
        target=pending.get("target"),
        parameters=dict(pending.get("parameters") or {}),
        summary=str(pending.get("summary") or "").strip(),
        canonical_target=str(pending.get("canonical_target") or "").strip(),
        auto_execute=False,
        subject=str(pending.get("subject") or "").strip(),
    )


def _is_desktop_cancel_reply(message: str) -> bool:
    normalized = _normalize_for_control(message)
    return normalized in DESKTOP_CANCEL_REPLIES


def _build_graph_context(*, flow_id: str | None = None, mode: str | None = None, intent: str | None = None) -> str:
    return _graph_resolver.build_context(flow_id=flow_id, mode=mode, intent=intent)


def _merge_context(*parts: str) -> str:
    chunks = [str(part).strip() for part in parts if str(part or "").strip()]
    return "\n\n".join(chunks)


def _format_grounding_contract(payload: dict | None) -> str:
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
            return (
                f"`{module_fact.get('path')}` dang ton tai trong inventory, "
                f"module id `{module_fact.get('module_id')}`, lane `{module_fact.get('live_lane')}`. "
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

    return None


def _self_query_should_override(self_query) -> bool:
    if not getattr(self_query, "activated", False):
        return False
    if getattr(self_query, "claim_label", "") == "unknown_needs_inspection":
        return False
    facts = list(getattr(self_query, "facts", []) or [])
    if not facts:
        return False
    return getattr(self_query, "query_type", "") in {"implementation_query", "runtime_state_query", "incident_query"}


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


async def _run_deep_reasoning(
    *,
    client: LLMClient,
    models: dict[str, str],
    escalation: dict[str, Any],
    context_bundle: str,
) -> dict[str, Any]:
    if not escalation.get("should_escalate"):
        return {"used": False, "latency_ms": 0, "error": None, "advisory": None}

    target_role = str(escalation.get("target_role") or "planner_reasoner")
    model = models.get(target_role) or models.get("reasoning")
    prompt = (
        "Return JSON only using this schema:\n"
        "{\n"
        '  "summary": "short advisory summary",\n'
        '  "findings": ["specific finding"],\n'
        '  "recommended_next_step": "safe next step",\n'
        '  "answer_style": "direct|careful|ask_clarifying"\n'
        "}\n\n"
        "This is advisory-only. Do not execute actions, do not change control_mode, "
        "and do not convert chat into execution.\n\n"
        f"Escalation reason: {escalation.get('reason')}\n"
        f"Priority: {escalation.get('priority')}\n\n"
        "[CONTEXT_BUNDLE]\n"
        f"{context_bundle}"
    )
    started = time.perf_counter()
    try:
        raw = await client.generate(
            prompt,
            model=model,
            system_prompt=(
                "You are a deep reasoning advisor for JARVIS. "
                "Return compact JSON only. Preserve deterministic safety gates."
            ),
            temperature=0.0,
            json_format=True,
            timeout=min(client.settings.ollama_generation_timeout, 90),
        )
        parsed = client.parse_json(raw)
        advisory = {
            "summary": str(parsed.get("summary") or "").strip(),
            "findings": [
                str(item).strip()
                for item in (parsed.get("findings") or [])
                if str(item).strip()
            ][:6],
            "recommended_next_step": str(parsed.get("recommended_next_step") or "").strip(),
            "answer_style": str(parsed.get("answer_style") or "direct").strip() or "direct",
        }
        if not advisory["summary"] and not advisory["findings"]:
            return {
                "used": False,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "error": "empty_advisory",
                "advisory": None,
                "model": model,
            }
        return {
            "used": True,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": None,
            "advisory": advisory,
            "model": model,
        }
    except Exception as exc:
        return {
            "used": False,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": str(exc).strip() or exc.__class__.__name__,
            "advisory": None,
            "model": model,
        }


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

async def run_lab_loop(goal: str, client: LLMClient, context: str = "") -> str:
    return await _run_lab_loop_traced(goal, client, context)
    settings = get_settings()
    commander = ScientistAgent(client) # Tổng tư lệnh (Gemma 4 26B)
    engineer = CoderAgent(client)     # Kỹ sư chuyên môn (Qwen 2.5 Coder 14B)
    critic = CriticAgent(client)
    judge = JudgeAgent(client)
    reviewer = CodeReviewer(client)    # Hậu kiểm (Gemma 4 26B)
    failure_analyzer = FailureAnalyzer(client)
    sandbox = SandboxRunner(mode=settings.lab_sandbox_mode, docker_image=settings.lab_docker_image)
    lab_runtime = sandbox.runtime_status
    strategy = StrategyMemory(settings.runtime_dir / "state" / "lab_strategy.json")
    emit_event(
        "progress",
        {
            "step": "LAB_RUNTIME_STATUS",
            "message": (
                f"LAB requested={lab_runtime.requested_mode} effective={lab_runtime.effective_mode} "
                f"ready={lab_runtime.writable_lab_ready} reason={lab_runtime.reason}"
            ),
            "runtime_state_path": sandbox.runtime_state_path,
        },
    )
    if lab_runtime.effective_mode != "docker":
        if goal:
            goal = (
                f"{goal}\n"
                "Read-only lab objective: diagnose real logic gaps in the current repository, "
                "validate them with safe experiments, and propose concrete fixes. "
                "Do not modify repository files in subprocess lab mode."
            )
        context = (
            f"{context}\n\n"
            "[LAB_CONSTRAINT]\n"
            f"{lab_runtime.effective_mode.capitalize()} lab mode is read-only diagnosis only. "
            "Do not modify repository files. "
            f"Use analysis, inspection, validation, and safe probes only. Runtime reason: {lab_runtime.reason}."
        ).strip()

    normalized_goal = _normalize_for_match(goal or "")
    if normalized_goal in {"ok", "lam di", "trien", "go", "start"}:
        goal = ""

    # 1. Resolve Goal Autonomy
    if not goal or goal.lower() in ["ok", "làm đi", "triển", "go", "start"]:
        if "Mục tiêu:" in context:
            goal = "Tiếp tục thực hiện mục tiêu kiến trúc vừa thảo luận."
        else:
            goal = "Thực hiện tự đánh giá hệ thống, tìm tính năng thiếu và triển khai nâng cấp."

    emit_event("progress", {"step": "LAB_START", "message": f"KHỞI ĐỘNG CHU KỲ TIẾN HÓA: {goal}"})
    
    current_iter = 0
    evaluation = None
    stagnant_rounds = 0
    while current_iter < settings.lab_max_iterations:
        current_iter += 1
        emit_event("progress", {"step": "HYPOTHESIS", "message": f"Lượt {current_iter}: Tổng Tư lệnh (26B) đang lập giả thuyết..."})
        
        # 1. Generate Hypothesis
        hypothesis = await commander.formulate_hypothesis(goal, context)
        
        # 2. Critic Review
        review = await critic.review_hypothesis(hypothesis, context)
        if not review["valid"]:
            emit_event("progress", {"step": "REVISE", "message": f"Tổng Tư Lệnh bác bỏ ý tưởng: {review['reasoning']}. Đang chỉnh sửa..."})
            continue

        # 3. Code Generation (Specialized Hand)
        emit_event("progress", {"step": "CODE", "message": f"Kỹ sư Coder (14B) đang chuyển hóa giả thuyết thành mã nguồn..."})
        code = await engineer.write_code(hypothesis, context)
        
        # 4. Code Review (The Brain)
        emit_event("progress", {"step": "CODE", "message": "Tổng Tư lệnh (26B) đang thẩm định mã nguồn..."})
        code_audit = await reviewer.review_code(code, str(hypothesis))
        if not code_audit["approved"]:
            emit_event("progress", {"step": "REVISE", "message": f"Mã nguồn bị bác bỏ: {code_audit['reasoning']}. Yêu cầu sửa lỗi..."})
            # To avoid infinite loop, we call coder again with fix suggestions
            code = await engineer.write_code(hypothesis, f"{context}\nFix suggestions: {code_audit['fix_suggestions']}")

        # 5. Sandbox Execution
        emit_event("progress", {"step": "EXECUTE", "message": "Đang triển khai thực thi trong Sandbox..."})
        workdir = settings.root_dir / "lab" / "experiments"
        result = await sandbox.execute_code(code, workdir)
        
        # 6. Judging
        emit_event("progress", {"step": "JUDGE", "message": "Tổng Tư lệnh (26B) đang kiểm định kết quả..."})
        evaluation = await judge.evaluate_result(result, goal)
        
        # 7. Learning from result
        if evaluation.score < 0.5:
            failure = await failure_analyzer.analyze_failure(result.get("error", "low score"), "")
            strategy.learn_from_result(str(hypothesis), False, failure.reason)
        else:
            strategy.learn_from_result(str(hypothesis), True, "Success")
            
        emit_event("progress", {"step": "EVALUATION", "message": f"Điểm chất lượng: {evaluation.score} | Trạng thái: {evaluation.verdict}"})
        
        if evaluation.verdict == "failed" and evaluation.score <= 0.2:
            stagnant_rounds += 1
        else:
            stagnant_rounds = 0

        if stagnant_rounds >= 3:
            emit_event("progress", {"step": "STOP", "message": "Dung som chu ky LAB vi chat luong thap lap lai nhieu luot."})
            break

        if evaluation.verdict == "improved" or evaluation.score > 0.9:
            break

    return f"Chu kỳ Tiến hóa hoàn tất sau {current_iter} lượt. Điểm cuối cùng: {evaluation.score if evaluation else 'N/A'}"


async def run_turn(message: str, session_id: str | None = None) -> dict:
    return await _run_turn_traced(message, session_id=session_id)
    settings = get_settings()
    client = LLMClient()
    kb = KnowledgeBase()
    history = _get_history(settings)
    _scheduler.record_activity()
    models = get_model_roles()
    
    # 1. Update History & Get Context
    history.save("user", message)
    recent_context = history.get_recent(limit=6)
    normalized_message = _normalize_for_match(message)

    # 2. Bypass Strategy: Separate Evolution from Research
    is_lab = (
        normalized_message.startswith("research:")
        or normalized_message.startswith("lab:")
        or normalized_message.startswith("evolve:")
    )
    
    if is_lab:
        clean_msg = message.split(":", 1)[1].strip() if ":" in message else message
        normalized_clean_msg = _normalize_for_match(clean_msg)
        is_evolution = any(p in clean_msg.lower() for p in ["nâng cấp", "tiến hóa", "tự làm", "hoàn thiện", "tự soi"])
        
        is_evolution = any(
            phrase in normalized_clean_msg
            for phrase in ("nang cap", "tien hoa", "tu lam", "hoan thien", "tu soi", "self upgrade")
        )

        from ecosystem.cognition.intent import IntentDecision
        intent = IntentDecision(
            intent="internal_evolution" if is_evolution else "external_research",
            mode="research",
            complexity="high",
            needs_knowledge=True,
            needs_execution=False,
            answer_model="reasoning",
            refined_query=clean_msg,
            confidence=1.0,
        )
        msg_type = "TIẾN HÓA NỘI TẠI (Self-Audit)" if is_evolution else "NGHIÊN CỨU NGOẠI VI (Deep Research)"
        emit_event("progress", {"step": "ANALYSIS", "message": f"DẠ SẾP! HỆ THỐNG XÁC ĐỊNH NHIỆM VỤ: {msg_type}. SIÊU NÃO BỘ 26B ĐANG VÀO CUỘC..."})
    else:
        # Standard flow for Chat mode
        intent = await analyze_intent(message, client, recent_context)
        emit_event("progress", {"step": "ANALYSIS", "message": f"Intent: {intent.intent} | Mode: {intent.mode}"})
    
    if intent.mode == "research":
        if intent.needs_knowledge:
            emit_event("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {intent.refined_query}"})
            lab_context = await asyncio.to_thread(kb.build_context, intent.refined_query)
            knowledge_hits = await asyncio.to_thread(kb.search, intent.refined_query)
            emit_event("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
        else:
            lab_context = ""
            knowledge_hits = []

        combined_context = recent_context
        if lab_context:
            combined_context = f"{recent_context}\n\n{lab_context}".strip()

        try:
            content = await run_lab_loop(intent.refined_query, client, combined_context)
        except Exception as e:
            content = _format_model_error(e)
            emit_event("error", {"message": content})
        model = models["reasoning"]
    else:
        if intent.needs_knowledge:
            emit_event("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {intent.refined_query}"})
            context = await asyncio.to_thread(kb.build_context, intent.refined_query)
            knowledge_hits = await asyncio.to_thread(kb.search, intent.refined_query)
            emit_event("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
        else:
            context = ""
            knowledge_hits = []

        model = models["fast"] if intent.answer_model == "fast" else models["reasoning"]
        if intent.mode in {"plan", "execute"}:
            model = models["reasoning"]

        # J3.5 Flow Mapping for Tasks
        if "tải lại benchmark" in message.lower() or "benchmark" in message.lower():
            intent.mode = "execute"
            intent.intent = "benchmark_reacquisition"
            intent.answer_model = "reasoning"

        system_prompt = _build_system_prompt(intent.mode, context)
        try:
            if intent.intent == "benchmark_reacquisition":
                import subprocess
                emit_event("progress", {"step": "EXECUTE", "message": "Executing Benchmark Re-acquisition script..."})
                # We use a non-blocking Popen but emit a progress event
                subprocess.Popen(["python", "lab/benchmarks/fetch_benchmarks.py"])
                content = "Pháp lệnh chuẩn. Đang tiến hành tải lại GSM8K, MMLU, HumanEval và MBPP. Sếp có thể theo dõi Console hoặc kiểm tra thư mục 'evaluation/benchmarks' trong giây lát."
                emit_event(
                    "benchmark_started",
                    {"status": "in_progress", "datasets": ["GSM8K", "MMLU", "HumanEval", "MBPP"]}
                )
            else:
                emit_event("progress", {"step": "REASONING", "message": f"Generating response using {model}..."})
                content = await client.generate(
                    message,
                    model=model,
                    system_prompt=system_prompt,
                    temperature=0.2,
                    timeout=client.settings.ollama_generation_timeout,
                )
        except Exception as e:
            content = _format_model_error(e)
            emit_event("error", {"message": content})

    history.save("assistant", content)

    result = {
        "content": content,
        "model": model,
        "mode": intent.mode,
        "intent": intent.intent,
        "complexity": intent.complexity,
        "knowledge_hits": [
            {
                "path": hit.path,
                "zone": hit.zone,
                "source": hit.source,
                "score": hit.score,
            }
            for hit in knowledge_hits
        ],
    }
    emit_event(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "intent": intent.intent,
            "model": model,
            "knowledge_hits": len(knowledge_hits),
            "intent_confidence_score": intent.confidence,
            "knowledge_conflict_score": getattr(kb, "knowledge_conflict_score", 0.0),
            "execution_failure_reason": content if "failed" in content.lower() else None,
        },
    )
    return result


async def _run_lab_loop_traced(goal: str, client: LLMClient, context: str = "") -> str:
    settings = get_settings()
    commander = ScientistAgent(client)
    engineer = CoderAgent(client)
    critic = CriticAgent(client)
    judge = JudgeAgent(client)
    reviewer = CodeReviewer(client)
    failure_analyzer = FailureAnalyzer(client)
    sandbox = SandboxRunner(mode=settings.lab_sandbox_mode, docker_image=settings.lab_docker_image)
    lab_runtime = sandbox.runtime_status
    strategy = StrategyMemory(settings.runtime_dir / "state" / "lab_strategy.json")

    with trace_span("lab_runtime", label="LAB Runtime"):
        emit_event(
            "progress",
            {
                "step": "LAB_RUNTIME_STATUS",
                "message": (
                    f"LAB requested={lab_runtime.requested_mode} effective={lab_runtime.effective_mode} "
                    f"ready={lab_runtime.writable_lab_ready} reason={lab_runtime.reason}"
                ),
                "runtime_state_path": sandbox.runtime_state_path,
            },
        )

    if lab_runtime.effective_mode != "docker":
        if goal:
            goal = (
                f"{goal}\n"
                "Read-only lab objective: diagnose real logic gaps in the current repository, "
                "validate them with safe experiments, and propose concrete fixes. "
                "Do not modify repository files in subprocess lab mode."
            )
        context = (
            f"{context}\n\n"
            "[LAB_CONSTRAINT]\n"
            f"{lab_runtime.effective_mode.capitalize()} lab mode is read-only diagnosis only. "
            "Do not modify repository files. "
            f"Use analysis, inspection, validation, and safe probes only. Runtime reason: {lab_runtime.reason}."
        ).strip()

    normalized_goal = _normalize_for_match(goal or "")
    if normalized_goal in {"ok", "lam di", "trien", "go", "start"}:
        goal = ""

    if not goal or normalized_goal in {"ok", "lam di", "trien", "go", "start"}:
        if "muc tieu:" in _normalize_for_match(context):
            goal = "Tiep tuc thuc hien muc tieu kien truc vua thao luan."
        else:
            goal = "Tu danh gia he thong, tim tinh nang thieu, va de xuat nang cap."

    emit_event("progress", {"step": "LAB_START", "message": f"Khoi dong chu ky LAB: {goal}"})

    current_iter = 0
    evaluation = None
    stagnant_rounds = 0
    while current_iter < settings.lab_max_iterations:
        current_iter += 1
        with trace_span("hypothesis", label="Hypothesis Design", metadata={"iteration": current_iter}):
            emit_event(
                "progress",
                {
                    "step": "HYPOTHESIS",
                    "message": f"Luot {current_iter}: dang lap gia thuyet va critic review.",
                },
            )
            hypothesis = await commander.formulate_hypothesis(goal, context)
            review = await critic.review_hypothesis(hypothesis, context)
        if not review["valid"]:
            emit_event(
                "progress",
                {
                    "step": "REVISE",
                    "message": f"Gia thuyet bi bac bo: {review['reasoning']}. Dang tao lai.",
                },
            )
            continue

        with trace_span("code", label="Code Generation", metadata={"iteration": current_iter}):
            emit_event("progress", {"step": "CODE", "message": "Coder dang chuyen hoa gia thuyet thanh ma nguon."})
            code = await engineer.write_code(hypothesis, context)

        with trace_span("code", label="Code Review", metadata={"iteration": current_iter}):
            emit_event("progress", {"step": "CODE", "message": "Dang tham dinh ma nguon truoc khi execute."})
            code_audit = await reviewer.review_code(code, str(hypothesis))
        if not code_audit["approved"]:
            emit_event(
                "progress",
                {
                    "step": "REVISE",
                    "message": f"Ma nguon bi bac bo: {code_audit['reasoning']}. Dang sua lai.",
                },
            )
            with trace_span("code", label="Code Revision", metadata={"iteration": current_iter}):
                code = await engineer.write_code(
                    hypothesis,
                    f"{context}\nFix suggestions: {code_audit['fix_suggestions']}",
                )

        with trace_span("execute", label="Sandbox Execution", metadata={"iteration": current_iter}):
            emit_event("progress", {"step": "EXECUTE", "message": "Dang execute trong sandbox."})
            workdir = settings.root_dir / "lab" / "experiments"
            result = await sandbox.execute_code(code, workdir)

        with trace_span("judge", label="Judgement", metadata={"iteration": current_iter}):
            emit_event("progress", {"step": "JUDGE", "message": "Dang cham diem ket qua va judge."})
            evaluation = await judge.evaluate_result(result, goal)

        if evaluation.score < 0.5:
            failure = await failure_analyzer.analyze_failure(result.get("error", "low score"), "")
            strategy.learn_from_result(str(hypothesis), False, failure.reason)
        else:
            strategy.learn_from_result(str(hypothesis), True, "Success")

        with trace_span("evaluation", label="Evaluation Result", metadata={"iteration": current_iter}):
            emit_event(
                "progress",
                {
                    "step": "EVALUATION",
                    "message": f"Diem chat luong: {evaluation.score} | verdict: {evaluation.verdict}",
                },
            )

        if evaluation.verdict == "failed" and evaluation.score <= 0.2:
            stagnant_rounds += 1
        else:
            stagnant_rounds = 0

        if stagnant_rounds >= 3:
            emit_event(
                "progress",
                {
                    "step": "STOP",
                    "message": "Dung som chu ky LAB vi chat luong thap lap lai nhieu luot.",
                },
            )
            break

        if evaluation.verdict == "improved" or evaluation.score > 0.9:
            break

    final_score = evaluation.score if evaluation else "N/A"
    return f"Chu ky tien hoa hoan tat sau {current_iter} luot. Diem cuoi cung: {final_score}"


async def _run_turn_traced(message: str, *, session_id: str | None = None) -> dict:
    settings = get_settings()
    client = LLMClient()
    memory_module = MemoryKnowledgeModule(
        settings=settings,
        history_factory=_get_history,
        knowledge_base_factory=KnowledgeBase,
        navigation_memory_factory=NavigationMemory,
    )
    kb = memory_module.knowledge_base()
    history = memory_module.history(session_id=session_id)
    self_router = SelfQueryRouter(root_dir=settings.root_dir, state_dir=settings.state_dir)
    self_profile = SelfProfileBuilder(root_dir=settings.root_dir, state_dir=settings.state_dir)
    _scheduler.record_activity()
    models = get_model_roles()

    with trace_scope(
        flow_id="generic",
        trace_kind="chat_turn",
        metadata={"message": message[:240], "session_id": session_id or "default"},
    ):
        preflight = prepare_turn_preflight(
            message=message,
            history=history,
            memory_module=memory_module,
            build_turn_note=_build_turn_note,
            format_turn_note=_format_turn_note,
            merge_context=_merge_context,
        )
        prior_turns = preflight["prior_turns"]
        turn_note = preflight["turn_note"]
        raw_prior_context = preflight["raw_prior_context"]
        prior_context = preflight["prior_context"]
        recent_context = preflight["recent_context"]
        office_result = await try_handle_office_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            settings=settings,
            prior_turns=prior_turns,
            is_confirmation_only=_is_confirmation_only,
            event_emitter=emit_event,
        )
        if office_result is not None:
            return office_result
        navigation_memory = memory_module.navigation_memory()
        execution_module = ExecutionLabModule(state_dir=settings.state_dir, outputs_dir=settings.outputs_dir)
        navigation_result = await try_handle_navigation_turn(
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            settings=settings,
            memory_module=memory_module,
            execution_module=execution_module,
            client=client,
            models=models,
            kb=kb,
            history=history,
            navigation_memory=navigation_memory,
            format_model_error=_format_model_error,
            event_emitter=emit_event,
        )
        if navigation_result is not None:
            return navigation_result
        desktop_pending = _latest_desktop_pending_action(prior_turns)
        if desktop_pending and _is_desktop_cancel_reply(message):
            return _finalize_short_circuit_turn(
                history=history,
                kb=kb,
                memory_module=memory_module,
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                intent=IntentDecision(
                    mode="execute",
                    intent="desktop_action",
                    complexity="low",
                    needs_knowledge=False,
                    needs_execution=True,
                    refined_query=str(desktop_pending.get("summary") or ""),
                    answer_model="desktop_action",
                    confidence=1.0,
                ),
                content="Da huy desktop action dang cho xac nhan.",
                model="desktop_action",
                action="desktop_action_cancelled",
                primary_lane="tool",
                detail_key="desktop_action",
                detail_value={"status": "cancelled", "pending_action": desktop_pending},
                result_sections={"desktop_action": {"status": "cancelled", "pending_action": desktop_pending}},
                event_emitter=emit_event,
            )
        if desktop_pending and _is_confirmation_only(message):
            execution_module = ExecutionLabModule(state_dir=settings.state_dir, outputs_dir=settings.outputs_dir)
            desktop_plan = _build_desktop_plan_from_pending(desktop_pending)
            desktop_tool_result = await execution_module.execute_tool_action_async(
                ToolActionRequest(
                    adapter_name=str(desktop_pending.get("adapter_name") or ""),
                    action=str(desktop_pending.get("tool_action") or ""),
                    target=desktop_pending.get("target"),
                    parameters=dict(desktop_pending.get("parameters") or {}),
                    confirmation_token=str(desktop_pending.get("confirmation_token") or ""),
                    confirmed=True,
                )
            )
            desktop_response = handle_desktop_action_response(
                desktop_plan=desktop_plan,
                desktop_tool_result=desktop_tool_result,
                kb=kb,
                memory_module=memory_module,
                self_query_claim=None,
                event_emitter=emit_event,
            )
            return _finalize_short_circuit_turn(
                history=history,
                kb=kb,
                memory_module=memory_module,
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                intent=IntentDecision(
                    mode="execute",
                    intent="desktop_action",
                    complexity="low",
                    needs_knowledge=False,
                    needs_execution=True,
                    refined_query=str(desktop_pending.get("summary") or ""),
                    answer_model="desktop_action",
                    confidence=1.0,
                ),
                content=str(desktop_response.get("content") or ""),
                model="desktop_action",
                action="desktop_action_confirmed",
                primary_lane="tool",
                detail_key="desktop_action",
                detail_value=desktop_tool_result,
                result_sections={"desktop_action": desktop_tool_result},
                event_emitter=emit_event,
            )
        self_understanding_query = _looks_like_self_understanding_query(message)
        desktop_plan = route_desktop_action(message, settings=settings)
        self_model_prelude = await run_self_model_prelude(
            message=message,
            self_router=self_router,
            direct_self_query_response=_direct_self_query_response,
            event_emitter=emit_event,
        )
        self_query = self_model_prelude["self_query"]
        direct_self_response = self_model_prelude["direct_self_response"]
        stage_result = await run_analysis_and_reasoning_stage(
            message=message,
            prior_context=prior_context,
            prior_turns=prior_turns,
            self_query=self_query,
            direct_self_response=direct_self_response,
            self_understanding_query=self_understanding_query,
            self_profile=self_profile,
            client=client,
            models=models,
            desktop_plan=desktop_plan,
            execution_module=execution_module,
            analyze_intent_fn=analyze_intent,
            normalize_for_match=_normalize_for_match,
            self_query_should_override=_self_query_should_override,
            intent_from_self_query=_intent_from_self_query,
            normalize_control_decision=_normalize_control_decision,
            control_for_desktop_action=_control_for_desktop_action,
            build_desktop_action_tool_request=_build_desktop_action_tool_request,
            should_escalate_reasoning=_should_escalate_reasoning,
            effective_retrieval_query=_effective_retrieval_query,
            build_generation_message=_build_generation_message,
            build_graph_context=_build_graph_context,
            build_reasoning_context_bundle=_build_reasoning_context_bundle,
            run_deep_reasoning=_run_deep_reasoning,
            event_emitter=emit_event,
        )
        intent = stage_result["intent"]
        control = stage_result["control"]
        desktop_tool_result = stage_result["desktop_tool_result"]
        reasoning_escalation = stage_result["reasoning_escalation"]
        flow_id = stage_result["flow_id"]
        retrieval_query = stage_result["retrieval_query"]
        generation_message = stage_result["generation_message"]
        self_understanding_context = stage_result["self_understanding_context"]
        graph_context = stage_result["graph_context"]
        reasoning_advisory = stage_result["reasoning_advisory"]
        publish_reasoning_coordination(
            flow_id=flow_id,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            intent=intent,
            control=control,
            self_query=self_query,
            reasoning_escalation=reasoning_escalation,
            reasoning_advisory=reasoning_advisory,
            trace_updater=update_trace_metadata,
            event_emitter=emit_event,
        )

        if control["control_mode"] == "experiment" and control["action"] == "execute_in_lab":
            lab_response = await handle_lab_execution_branch(
                control=control,
                message=message,
                retrieval_query=retrieval_query,
                recent_context=recent_context,
                intent=intent,
                kb=kb,
                memory_module=memory_module,
                self_query=self_query,
                graph_context=graph_context,
                client=client,
                models=models,
                merge_context=_merge_context,
                execution_module=execution_module,
                run_lab_loop=_run_lab_loop_traced,
                format_model_error=_format_model_error,
                event_emitter=emit_event,
            )
            content = lab_response["content"]
            model = lab_response["model"]
            knowledge_hits = lab_response["knowledge_hits"]
            grounding_contract = lab_response["grounding_contract"]
        else:
            if desktop_plan.matched:
                desktop_response = handle_desktop_action_response(
                    desktop_plan=desktop_plan,
                    desktop_tool_result=desktop_tool_result,
                    kb=kb,
                    memory_module=memory_module,
                    self_query_claim=self_query.claim_label if self_query.activated else None,
                    event_emitter=emit_event,
                )
                content = desktop_response["content"]
                model = desktop_response["model"]
                knowledge_hits = desktop_response["knowledge_hits"]
                context = desktop_response["context"]
                grounding_contract = desktop_response["grounding_contract"]
            elif direct_self_response:
                direct_response = handle_direct_self_response(
                    content=direct_self_response,
                    kb=kb,
                    memory_module=memory_module,
                    self_query_claim=self_query.claim_label,
                    event_emitter=emit_event,
                )
                content = direct_response["content"]
                model = direct_response["model"]
                knowledge_hits = direct_response["knowledge_hits"]
                context = direct_response["context"]
                grounding_contract = direct_response["grounding_contract"]
            elif control.get("response_override"):
                gate_response = handle_control_gate_response(
                    control=control,
                    reasoning_advisory=reasoning_advisory,
                    kb=kb,
                    memory_module=memory_module,
                    self_query_claim=self_query.claim_label if self_query.activated else None,
                    append_gate_advisory=_append_gate_advisory,
                    event_emitter=emit_event,
                )
                content = gate_response["content"]
                model = gate_response["model"]
                knowledge_hits = gate_response["knowledge_hits"]
                context = gate_response["context"]
                grounding_contract = gate_response["grounding_contract"]
            else:
                answer_response = await handle_general_answer_branch(
                    message=message,
                    retrieval_query=retrieval_query,
                    generation_message=generation_message,
                    raw_prior_context=raw_prior_context,
                    graph_context=graph_context,
                    self_understanding_context=self_understanding_context,
                    reasoning_advisory=reasoning_advisory,
                    intent=intent,
                    kb=kb,
                    memory_module=memory_module,
                    self_query=self_query,
                    client=client,
                    models=models,
                    looks_like_live_news_query=_looks_like_live_news_query,
                    build_unverified_news_response=_build_unverified_news_response,
                    pick_chat_response_model=_pick_chat_response_model,
                    build_system_prompt=_build_system_prompt,
                    merge_self_context=_merge_self_context,
                    format_grounding_contract=_format_grounding_contract,
                    merge_reasoning_advisory=_merge_reasoning_advisory,
                    format_model_error=_format_model_error,
                    event_emitter=emit_event,
                )
                content = answer_response["content"]
                model = answer_response["model"]
                knowledge_hits = answer_response["knowledge_hits"]
                context = answer_response["context"]
                grounding_contract = answer_response["grounding_contract"]

        return finalize_kernel_turn(
            history=history,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            intent=intent,
            control=control,
            content=content,
            model=model,
            desktop_plan=desktop_plan,
            desktop_tool_result=desktop_tool_result,
            self_query=self_query,
            reasoning_escalation=reasoning_escalation,
            reasoning_advisory=reasoning_advisory,
            grounding_contract=grounding_contract,
            knowledge_hits=knowledge_hits,
            kb=kb,
            event_emitter=emit_event,
        )
