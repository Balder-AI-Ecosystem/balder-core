from __future__ import annotations

from typing import Any

from ecosystem.observability.events import emit_event
from ecosystem.runtime.kernel_coordination import publish_reasoning_coordination
from ecosystem.runtime.kernel_prelude import run_self_model_prelude
from ecosystem.runtime.kernel_stage_runner import run_analysis_and_reasoning_stage


async def run_reasoning_stage_bundle(
    *,
    message: str,
    prior_context: str,
    prior_turns: list[dict[str, Any]],
    self_router,
    self_profile,
    client,
    models: dict[str, str],
    desktop_plan,
    surface_decision,
    execution_module,
    turn_note: dict[str, Any],
    session_id: str | None,
    analyze_intent_fn,
    direct_self_query_response,
    looks_like_self_understanding_query,
    normalize_for_match,
    self_query_should_override,
    intent_from_self_query,
    normalize_control_decision,
    control_for_desktop_action,
    build_desktop_action_tool_request,
    should_escalate_reasoning,
    effective_retrieval_query,
    build_generation_message,
    build_graph_context,
    build_reasoning_context_bundle,
    run_deep_reasoning,
    update_trace_metadata,
    event_emitter=emit_event,
) -> dict[str, Any]:
    self_understanding_query = looks_like_self_understanding_query(message)
    self_model_prelude = await run_self_model_prelude(
        message=message,
        self_router=self_router,
        direct_self_query_response=direct_self_query_response,
        event_emitter=event_emitter,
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
        surface_decision=surface_decision,
        execution_module=execution_module,
        analyze_intent_fn=analyze_intent_fn,
        normalize_for_match=normalize_for_match,
        self_query_should_override=self_query_should_override,
        intent_from_self_query=intent_from_self_query,
        normalize_control_decision=normalize_control_decision,
        control_for_desktop_action=control_for_desktop_action,
        build_desktop_action_tool_request=build_desktop_action_tool_request,
        should_escalate_reasoning=should_escalate_reasoning,
        effective_retrieval_query=effective_retrieval_query,
        build_generation_message=build_generation_message,
        build_graph_context=build_graph_context,
        build_reasoning_context_bundle=build_reasoning_context_bundle,
        run_deep_reasoning=run_deep_reasoning,
        event_emitter=event_emitter,
    )
    publish_reasoning_coordination(
        flow_id=stage_result["flow_id"],
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=stage_result["intent"],
        control=stage_result["control"],
        self_query=self_query,
        reasoning_escalation=stage_result["reasoning_escalation"],
        reasoning_advisory=stage_result["reasoning_advisory"],
        belief_summary=stage_result.get("belief_summary"),
        trace_updater=update_trace_metadata,
        event_emitter=event_emitter,
    )
    return {"self_query": self_query, "direct_self_response": direct_self_response, **stage_result}
