from __future__ import annotations

from typing import Any

from ecosystem.cognition.intent import IntentDecision
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_span


async def run_analysis_and_reasoning_stage(
    *,
    message: str,
    prior_context: str,
    prior_turns: list[dict[str, Any]],
    self_query,
    direct_self_response: str | None,
    self_understanding_query: bool,
    self_profile,
    client,
    models: dict[str, str],
    desktop_plan,
    execution_module,
    analyze_intent_fn,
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
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    normalized_control = normalize_for_match(message)
    forced_experiment = normalized_control.startswith("lab:") or normalized_control.startswith("evolve:")

    if forced_experiment:
        clean_msg = message.split(":", 1)[1].strip() if ":" in message else message
        normalized_clean_msg = normalize_for_match(clean_msg)
        is_evolution = any(
            phrase in normalized_clean_msg
            for phrase in ("nang cap", "tien hoa", "tu lam", "hoan thien", "tu soi", "self upgrade")
        )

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
        msg_type = "self-audit" if is_evolution else "deep research"
        with trace_span("analysis", label="Intent Analysis"):
            emit_event(
                "progress",
                {
                    "step": "ANALYSIS",
                    "message": f"Intent route forced to experiment lane: {msg_type}.",
                },
            )
    elif self_query_should_override(self_query):
        intent = intent_from_self_query(message, self_query)
        with trace_span("analysis", label="Intent Analysis"):
            emit_event(
                "progress",
                {
                    "step": "ANALYSIS",
                    "message": f"Intent resolved locally from self-model: {intent.intent} | Mode: {intent.mode}",
                },
            )
    else:
        with trace_span("analysis", label="Intent Analysis"):
            intent = await analyze_intent_fn(message, client, prior_context)
            emit_event("progress", {"step": "ANALYSIS", "message": f"Intent: {intent.intent} | Mode: {intent.mode}"})

    control = normalize_control_decision(
        message=message,
        intent=intent,
        prior_turns=prior_turns,
    )
    control = control_for_desktop_action(control, desktop_plan)
    desktop_tool_result = None
    if desktop_plan.matched:
        desktop_request = build_desktop_action_tool_request(desktop_plan)
        if desktop_request is not None:
            with trace_span("desktop_action", label="Desktop Action Routing"):
                emit_event(
                    "progress",
                    {
                        "step": "DESKTOP_ACTION",
                        "message": f"Desktop action routed: {desktop_plan.summary}",
                    },
                )
                desktop_tool_result = await execution_module.execute_tool_action_async(desktop_request)

    reasoning_escalation = should_escalate_reasoning(
        message=message,
        intent=intent,
        control_mode=control["control_mode"],
        prior_turns=prior_turns,
        self_query=self_query,
        direct_self_response=direct_self_response,
    )
    flow_id = "research_lab" if control["control_mode"] == "experiment" else "chat"
    retrieval_query = effective_retrieval_query(message, intent, prior_turns)
    generation_message = build_generation_message(message, intent, prior_turns)
    self_understanding_context = self_profile.render_context() if self_understanding_query else ""
    graph_context = ""
    if (
        not direct_self_response
        and (
            control["control_mode"] == "experiment"
            or intent.mode in {"plan", "causal"}
            or intent.intent in {"internal_evolution", "external_research", "benchmark_reacquisition"}
        )
    ):
        graph_context = build_graph_context(flow_id=flow_id, mode=intent.mode, intent=intent.intent)
    reasoning_advisory = await run_deep_reasoning(
        client=client,
        models=models,
        escalation=reasoning_escalation,
        context_bundle=build_reasoning_context_bundle(
            message=message,
            intent=intent,
            control=control,
            prior_turns=prior_turns,
            self_query=self_query,
            graph_context=graph_context,
            retrieval_query=retrieval_query,
        ),
    )
    return {
        "intent": intent,
        "control": control,
        "desktop_tool_result": desktop_tool_result,
        "reasoning_escalation": reasoning_escalation,
        "flow_id": flow_id,
        "retrieval_query": retrieval_query,
        "generation_message": generation_message,
        "self_understanding_context": self_understanding_context,
        "graph_context": graph_context,
        "reasoning_advisory": reasoning_advisory,
    }
