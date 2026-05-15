import asyncio
import json
from functools import partial
from pathlib import Path
from typing import Any

from ecosystem.domains.action_router import HandlerOutcome, TurnRoutingSnapshot, TurnSurfaceDecision, route_turn_surface
from ecosystem.domains.action_router.routing_heuristics import summarize_capability_payload
from ecosystem.domains.action_router.surface_routing_scores import compute_surface_routing_scores
from ecosystem.domains.action_router.routing_self_repair import (
    detect_router_correction,
    record_router_correction,
    router_correction_response,
    router_self_repair_dir,
)
from ecosystem.domains.desktop import DesktopActionPlan
from ecosystem.domains.desktop_control import ToolActionManager
from ecosystem.domains.memory.knowledge import KnowledgeBase
from ecosystem.intelligence.agents.coder import CoderAgent
from ecosystem.intelligence.agents.critic import CriticAgent
from ecosystem.intelligence.agents.failure_analyzer import FailureAnalyzer
from ecosystem.intelligence.agents.judge import JudgeAgent
from ecosystem.intelligence.agents.reviewer import CodeReviewer
from ecosystem.intelligence.agents.scientist import ScientistAgent
from ecosystem.intelligence.graph import GraphResolver
from ecosystem.intelligence.llm_serving import LLMClient, get_model_roles
from ecosystem.intelligence.self_model import SelfProfileBuilder, SelfQueryRouter
from ecosystem.kernel.execution_handoff import build_execution_lab_module
from ecosystem.kernel.intent import IntentDecision, analyze_intent
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_scope, trace_span, update_trace_metadata
from ecosystem.domains.memory.history import ChatHistory, chat_history_path
from ecosystem.domains.web import NavigationMemory
from ecosystem.domains.memory import MemoryKnowledgeModule
from ecosystem.domains.memory.strategy import StrategyMemory
from ecosystem.config import get_settings
from ecosystem.contracts import TaskRequest, TaskResult
from ecosystem.runtime.autonomy_control import AutonomyRunController
from ecosystem.runtime.kernel_prelude import prepare_turn_preflight
from ecosystem.runtime.office_turns import try_handle_office_turn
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
    _looks_like_live_news_query,
    _normalize_control_decision,
    _normalize_for_match,
)
from ecosystem.runtime.service_scheduler import EvolutionScheduler
from ecosystem.runtime.orchestrator_deep_reasoning import _run_deep_reasoning
from ecosystem.runtime.orchestrator_desktop_pending import (
    _build_desktop_plan_from_pending,
    _is_desktop_cancel_reply,
    _is_desktop_confirm_reply,
    _latest_desktop_pending_action,
)
from ecosystem.runtime.orchestrator_desktop_stage import maybe_handle_pending_desktop_turn
from ecosystem.runtime.orchestrator_entry_helpers import (
    build_graph_context as _build_graph_context,
    get_history as _get_history,
)
from ecosystem.runtime.orchestrator_finalize_stage import finalize_reasoning_stage
from ecosystem.runtime.orchestrator_pre_route_stage import maybe_handle_pre_route_short_circuit
from ecosystem.runtime.orchestrator_route_stage import run_route_stage
from ecosystem.runtime.orchestrator_reasoning_handoff_stage import run_reasoning_handoff_stage
from ecosystem.runtime.orchestrator_surface_dispatch_stage import maybe_dispatch_surface_turn
from ecosystem.runtime.orchestrator_prompt_utils import (
    _build_system_prompt,
    _format_grounding_contract,
    _format_model_error,
    _merge_context,
)
from ecosystem.runtime.orchestrator_reasoning_stage import run_reasoning_stage_bundle
from ecosystem.runtime.orchestrator_reasoning_context import (
    _append_gate_advisory,
    _build_reasoning_context_bundle,
    _merge_reasoning_advisory,
    _merge_self_context,
)
from ecosystem.runtime.orchestrator_self_query import (
    _direct_self_query_response,
    _intent_from_self_query,
    _looks_like_self_understanding_query,
    _pick_chat_response_model,
    _self_query_should_override,
    _should_escalate_reasoning,
)
from ecosystem.runtime.orchestrator_turn_contract import (
    build_chat_turn_task_request,
    new_turn_task_id,
    turn_response_dict_to_task_result,
)
from ecosystem.runtime_surface.dashboard_live_demo import get_dashboard_live_demo_payload
from ecosystem.runtime.turn_handlers import (
    _finalize_short_circuit_turn,
    try_handle_navigation_turn,
)
from ecosystem.skills import build_sandbox_runner, resolve_skill_repo_path
# Initialize Global Singleton for the Heartbeat
_autonomy_controller = AutonomyRunController()
_scheduler = EvolutionScheduler(LLMClient(), controller=_autonomy_controller)
_graph_resolver = GraphResolver()
def get_scheduler():
    return _scheduler


def get_autonomy_controller():
    return _autonomy_controller


_build_graph_context = partial(_build_graph_context, graph_resolver=_graph_resolver)


async def run_lab_loop(goal: str, client: LLMClient, context: str = "") -> str:
    return await _run_lab_loop_traced(goal, client, context)


async def run_turn(message: str, session_id: str | None = None, chat_mode: str = "auto") -> dict:
    return await _run_turn_traced(message, session_id=session_id, chat_mode=chat_mode)


async def run_turn_as_task(
    message: str, session_id: str | None = None, chat_mode: str = "auto"
) -> tuple[dict[str, Any], TaskRequest, TaskResult]:
    """Run one chat turn and return legacy dict plus ``TaskRequest`` / ``TaskResult`` (G1 pilot)."""
    tid = new_turn_task_id()
    req = build_chat_turn_task_request(message, session_id, task_id=tid)
    payload = await _run_turn_traced(message, session_id=session_id, task_id=tid, chat_mode=chat_mode)
    return payload, req, turn_response_dict_to_task_result(tid, payload)

async def _run_lab_loop_traced(goal: str, client: LLMClient, context: str = "") -> str:
    settings = get_settings()
    commander = ScientistAgent(client)
    engineer = CoderAgent(client)
    critic = CriticAgent(client)
    judge = JudgeAgent(client)
    reviewer = CodeReviewer(client)
    failure_analyzer = FailureAnalyzer(client)
    sandbox = build_sandbox_runner(mode=settings.lab_sandbox_mode, docker_image=settings.lab_docker_image)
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
            skill_lab_path = resolve_skill_repo_path("skill-lab")
            workdir = (
                skill_lab_path / "lab" / "experiments"
                if skill_lab_path is not None
                else settings.tmp_dir / "lab_experiments_fallback"
            )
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

        if stagnant_rounds >= 2:
            emit_event("progress", {
                "step": "AGI_FALLBACK", 
                "message": "Phát hiện hệ thống bế tắc (Stagnation). Đang kích hoạt Fallback AI/Human..."
            })
            try:
                from ecosystem.intelligence.agents.agi_fallback import AGIFallbackMechanism
                fallback = AGIFallbackMechanism()
                
                # 1. Thử nhờ ChatGPT qua Browser
                chatgpt_solution = await fallback.ask_chatgpt_via_browser(evaluation.reason if hasattr(evaluation, 'reason') else "Logic Error", str(code))
                
                if chatgpt_solution:
                    context = f"{context}\n\n[GỢI Ý TỪ CHATGPT (WEB)]\n{chatgpt_solution}"
                    stagnant_rounds = 0  # Reset để thử lại với gợi ý mới
                    continue
                
                # 2. Nếu ChatGPT fail, gọi Operator (Human-in-the-loop)
                human_suggestion = await fallback.ask_human_for_help("Lỗi không thể giải quyết qua code review và ChatGPT.")
                context = f"{context}\n\n[GỢI Ý TỪ CON NGƯỜI (OPERATOR)]\n{human_suggestion}"
                stagnant_rounds = 0
                continue
            except Exception as e:
                emit_event("progress", {"step": "STOP", "message": f"Lỗi trong quá trình Fallback: {e}. Dừng chu kỳ LAB."})
                break

        if evaluation.verdict == "improved" or evaluation.score > 0.9:
            break

    final_score = evaluation.score if evaluation else "N/A"
    return f"Chu ky tien hoa hoan tat sau {current_iter} luot. Diem cuoi cung: {final_score}"


async def _run_turn_traced(
    message: str, *, session_id: str | None = None, task_id: str | None = None, chat_mode: str = "auto"
) -> dict:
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
        turn_task_id = task_id or new_turn_task_id()
        turn_req = build_chat_turn_task_request(message, session_id, task_id=turn_task_id)
        update_trace_metadata(
            metadata={
                "task_id": turn_task_id,
                "task_type": turn_req.task_type,
                "capability": turn_req.capability,
            }
        )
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
        normalized_message = _normalize_for_match(message)
        router_correction = detect_router_correction(message, prior_turns, session_id=session_id)
        pre_route_result = await maybe_handle_pre_route_short_circuit(
            message=message,
            session_id=session_id,
            normalized_message=normalized_message,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            settings=settings,
            router_correction=router_correction,
            finalize_short_circuit_turn=_finalize_short_circuit_turn,
            get_dashboard_live_demo_payload=get_dashboard_live_demo_payload,
            record_router_correction=record_router_correction,
            router_self_repair_dir=router_self_repair_dir,
            router_correction_response=router_correction_response,
            turn_surface_decision_cls=TurnSurfaceDecision,
            intent_decision_cls=IntentDecision,
            event_emitter=emit_event,
        )
        if pre_route_result is not None:
            return pre_route_result
        navigation_memory = memory_module.navigation_memory()
        desktop_plan = DesktopActionPlan()
        desktop_pending = _latest_desktop_pending_action(prior_turns)
        desktop_pending_reply = bool(desktop_pending and (_is_desktop_confirm_reply(message) or _is_desktop_cancel_reply(message)))
        surface_decision = route_turn_surface(
            message,
            settings=settings,
            prior_turns=prior_turns,
            navigation_memory=navigation_memory,
            is_confirmation_only=_is_confirmation_only,
            desktop_pending_reply=desktop_pending_reply,
            turn_note=turn_note,
            session_id=session_id,
            mode_override=chat_mode,
        )
        desktop_plan = surface_decision.desktop_plan
        routing_snapshot = TurnRoutingSnapshot.from_surface(surface_decision)
        routing_snapshot.infer_action_mode(message)
        routing_snapshot.apply_preflight_ambiguous(surface_decision.preflight)
        score_bundle = compute_surface_routing_scores(
            message,
            settings=settings,
            prior_turns=prior_turns,
            navigation_memory=navigation_memory,
            is_confirmation_only=_is_confirmation_only,
            desktop_pending_reply=desktop_pending_reply,
            turn_note=turn_note,
            session_id=session_id,
            mode_override=chat_mode,
        )
        routing_snapshot.apply_score_bundle(
            chosen_surface=surface_decision.action_surface,
            bundle=score_bundle,
        )
        try:
            routing_snapshot.capability_snapshot = summarize_capability_payload(
                get_dashboard_live_demo_payload()
            )
        except Exception:
            routing_snapshot.capability_snapshot = {"wired": False}
        update_trace_metadata(metadata=surface_decision.to_metadata())
        update_trace_metadata(metadata=routing_snapshot.to_metadata())
        emit_event(
            "progress",
            {
                "step": "ACTION_ROUTER",
                "session_id": session_id or "default",
                "message": (
                    f"Turn classified as {surface_decision.turn_kind}/{surface_decision.action_surface} "
                    f"via {surface_decision.routing_source}."
                ),
                **surface_decision.to_metadata(),
            },
        )
        route_stage_result = await run_route_stage(
            message=message,
            session_id=session_id,
            task_id=task_id,
            settings=settings,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            surface_decision=surface_decision,
            routing_snapshot=routing_snapshot,
            build_sandbox_runner=build_sandbox_runner,
            run_turn_traced=_run_turn_traced,
            event_emitter=emit_event,
        )
        if route_stage_result is not None:
            return route_stage_result

        surface_dispatch_result = await maybe_dispatch_surface_turn(
            message=message,
            session_id=session_id,
            settings=settings,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            prior_turns=prior_turns,
            navigation_memory=navigation_memory,
            client=client,
            models=models,
            surface_decision=surface_decision,
            routing_snapshot=routing_snapshot,
            emit_event=emit_event,
            update_trace_metadata=update_trace_metadata,
            try_handle_office_turn=try_handle_office_turn,
            office_is_confirmation_only=_is_confirmation_only,
            try_handle_navigation_turn=try_handle_navigation_turn,
            finalize_short_circuit_turn=_finalize_short_circuit_turn,
            build_execution_lab_module=build_execution_lab_module,
            format_model_error=_format_model_error,
        )
        if surface_dispatch_result is not None:
            return surface_dispatch_result
        execution_module = build_execution_lab_module(
            state_dir=settings.state_dir,
            outputs_dir=settings.outputs_dir,
        )
        desktop_stage_result = await maybe_handle_pending_desktop_turn(
            message=message,
            surface_decision=surface_decision,
            session_id=session_id,
            settings=settings,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            desktop_pending=desktop_pending,
            is_desktop_cancel_reply=_is_desktop_cancel_reply,
            is_desktop_confirm_reply=_is_desktop_confirm_reply,
            build_desktop_plan_from_pending=_build_desktop_plan_from_pending,
            event_emitter=emit_event,
        )
        if desktop_stage_result is not None:
            return desktop_stage_result
        return await run_reasoning_handoff_stage(
            message=message,
            raw_prior_context=raw_prior_context,
            recent_context=recent_context,
            prior_context=prior_context,
            prior_turns=prior_turns,
            settings=settings,
            turn_note=turn_note,
            history=history,
            kb=kb,
            memory_module=memory_module,
            session_id=session_id,
            self_router=self_router,
            self_profile=self_profile,
            client=client,
            models=models,
            desktop_plan=desktop_plan,
            surface_decision=surface_decision,
            routing_snapshot=routing_snapshot,
            build_execution_lab_module=build_execution_lab_module,
            run_reasoning_stage_bundle=run_reasoning_stage_bundle,
            finalize_reasoning_stage=finalize_reasoning_stage,
            analyze_intent_fn=analyze_intent,
            direct_self_query_response=_direct_self_query_response,
            looks_like_self_understanding_query=_looks_like_self_understanding_query,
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
            update_trace_metadata=update_trace_metadata,
            merge_context=_merge_context,
            append_gate_advisory=_append_gate_advisory,
            run_lab_loop=_run_lab_loop_traced,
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
