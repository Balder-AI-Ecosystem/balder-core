from __future__ import annotations

from ecosystem.runtime.kernel_router import _format_desktop_action_response
from ecosystem.runtime.orchestrator_response_stage import (
    finalize_kernel_turn,
    handle_control_gate_response,
    handle_desktop_action_response,
    handle_direct_self_response,
    handle_general_answer_branch,
    handle_lab_execution_branch,
)
from ecosystem.runtime.turn_handler_memory_helpers import recover_knowledge_with_skill_fallback as _recover_knowledge_with_skill_fallback
from ecosystem.runtime.turn_handler_surface_helpers import desktop_pending_action as _desktop_pending_action


async def finalize_reasoning_stage(
    *,
    message: str,
    raw_prior_context: str,
    recent_context: str,
    kb,
    memory_module,
    history,
    session_id: str | None,
    turn_note,
    surface_decision,
    routing_snapshot,
    desktop_plan,
    client,
    models,
    self_query,
    direct_self_response,
    stage_result,
    merge_context,
    append_gate_advisory,
    run_lab_loop,
    looks_like_live_news_query,
    build_unverified_news_response,
    pick_chat_response_model,
    build_system_prompt,
    merge_self_context,
    format_grounding_contract,
    merge_reasoning_advisory,
    format_model_error,
    event_emitter,
):
    intent = stage_result["intent"]
    control = stage_result["control"]
    desktop_tool_result = stage_result["desktop_tool_result"]
    reasoning_escalation = stage_result["reasoning_escalation"]
    retrieval_query = stage_result["retrieval_query"]
    generation_message = stage_result["generation_message"]
    self_understanding_context = stage_result["self_understanding_context"]
    graph_context = stage_result["graph_context"]
    reasoning_advisory = stage_result["reasoning_advisory"]
    belief_summary = stage_result.get("belief_summary")

    if control["control_mode"] == "experiment" and control["action"] == "execute_in_lab":
        branch = await handle_lab_execution_branch(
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
            merge_context=merge_context,
            execution_module=stage_result["execution_module"],
            run_lab_loop=run_lab_loop,
            format_model_error=format_model_error,
            recover_knowledge_with_skill_fallback=_recover_knowledge_with_skill_fallback,
            event_emitter=event_emitter,
        )
        content = branch["content"]
        model = branch["model"]
        knowledge_hits = branch["knowledge_hits"]
        grounding_contract = branch["grounding_contract"]
    else:
        effective_direct_self_response = None if surface_decision.action_surface == "lab" else direct_self_response
        if surface_decision.action_surface == "desktop" and desktop_plan.matched:
            branch = handle_desktop_action_response(
                desktop_plan=desktop_plan,
                desktop_tool_result=desktop_tool_result,
                kb=kb,
                memory_module=memory_module,
                self_query_claim=self_query.claim_label if self_query.activated else None,
                format_desktop_action_response=_format_desktop_action_response,
                event_emitter=event_emitter,
            )
        elif effective_direct_self_response:
            branch = handle_direct_self_response(
                content=effective_direct_self_response,
                kb=kb,
                memory_module=memory_module,
                self_query_claim=self_query.claim_label,
                event_emitter=event_emitter,
            )
        elif control.get("response_override"):
            branch = handle_control_gate_response(
                control=control,
                reasoning_advisory=reasoning_advisory,
                kb=kb,
                memory_module=memory_module,
                self_query_claim=self_query.claim_label if self_query.activated else None,
                append_gate_advisory=append_gate_advisory,
                event_emitter=event_emitter,
            )
        else:
            branch = await handle_general_answer_branch(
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
                looks_like_live_news_query=looks_like_live_news_query,
                build_unverified_news_response=build_unverified_news_response,
                pick_chat_response_model=pick_chat_response_model,
                build_system_prompt=build_system_prompt,
                merge_self_context=merge_self_context,
                format_grounding_contract=format_grounding_contract,
                merge_reasoning_advisory=merge_reasoning_advisory,
                format_model_error=format_model_error,
                recover_knowledge_with_skill_fallback=_recover_knowledge_with_skill_fallback,
                event_emitter=event_emitter,
            )
        content = branch["content"]
        model = branch["model"]
        knowledge_hits = branch["knowledge_hits"]
        grounding_contract = branch["grounding_contract"]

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
        surface_decision=surface_decision,
        self_query=self_query,
        reasoning_escalation=reasoning_escalation,
        reasoning_advisory=reasoning_advisory,
        belief_summary=belief_summary,
        grounding_contract=grounding_contract,
        knowledge_hits=knowledge_hits,
        kb=kb,
        desktop_pending_action=_desktop_pending_action,
        routing_snapshot=routing_snapshot,
        event_emitter=event_emitter,
    )
