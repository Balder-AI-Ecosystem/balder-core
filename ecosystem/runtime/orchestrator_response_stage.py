from __future__ import annotations

from typing import Any

from ecosystem.domains.action_router import record_routing_outcome
from ecosystem.domains.action_router.turn_result_contract import build_turn_result_contract
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_span
from ecosystem.runtime.belief_calibration import record_belief_calibration_event
from ecosystem.runtime.belief_policy import evaluate_belief_policy, summarize_belief_policy_analytics
from ecosystem.runtime.belief_reliability import belief_reliability
from ecosystem.runtime.belief_state import extend_belief_summary
from ecosystem.runtime.kernel_router import embed_inline_context_for_gemma4, tighten_generation_message_for_gemma4


def handle_desktop_action_response(
    *,
    desktop_plan,
    desktop_tool_result,
    kb,
    memory_module,
    self_query_claim: str | None,
    format_desktop_action_response,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit = event_emitter
    with trace_span("desktop_action", label="Desktop Action Response"):
        emit("progress", {"step": "DESKTOP_ACTION", "message": "Returning desktop action result."})
    return {
        "content": format_desktop_action_response(desktop_plan, desktop_tool_result or {"status": "blocked"}),
        "model": "desktop_action",
        "knowledge_hits": [],
        "context": "",
        "grounding_contract": memory_module.assess_grounding(
            kb,
            [],
            primary_lane="tool",
            self_query_claim=self_query_claim,
        ),
    }


def handle_direct_self_response(
    *,
    content: str,
    kb,
    memory_module,
    self_query_claim: str | None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit = event_emitter
    with trace_span("self_model", label="Self Model Direct Response"):
        emit("progress", {"step": "SELF_MODEL", "message": "Returning direct response from self-model evidence."})
    with trace_span("reasoning", label="Reasoning / Response"):
        emit("progress", {"step": "REASONING", "message": "Composing response from direct self-model evidence."})
    return {
        "content": content,
        "model": "self_model_direct",
        "knowledge_hits": [],
        "context": "",
        "grounding_contract": memory_module.assess_grounding(
            kb,
            [],
            primary_lane="self",
            self_query_claim=self_query_claim,
        ),
    }


def handle_control_gate_response(
    *,
    control: dict[str, Any],
    reasoning_advisory: dict[str, Any],
    kb,
    memory_module,
    self_query_claim: str | None,
    append_gate_advisory,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit = event_emitter
    with trace_span("gate", label="Control Gate"):
        emit("progress", {"step": "GATE", "message": f"Turn held at {control['control_mode']}::{control['action']}."})
        content = append_gate_advisory(str(control["response_override"]), reasoning_advisory)
    with trace_span("reasoning", label="Reasoning / Response"):
        emit("progress", {"step": "REASONING", "message": "Composing response from control gate decision."})
    return {
        "content": content,
        "model": "control_gate",
        "knowledge_hits": [],
        "context": "",
        "grounding_contract": memory_module.assess_grounding(
            kb,
            [],
            primary_lane="control",
            self_query_claim=self_query_claim,
        ),
    }


async def handle_lab_execution_branch(
    *,
    control: dict[str, Any],
    message: str,
    retrieval_query: str,
    recent_context: str,
    intent,
    kb,
    memory_module,
    self_query,
    graph_context: str,
    client,
    models: dict[str, str],
    merge_context,
    execution_module,
    run_lab_loop,
    format_model_error,
    recover_knowledge_with_skill_fallback,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit = event_emitter
    execution_query = str(control.get("execution_query") or retrieval_query or message).strip()
    if intent.needs_knowledge:
        with trace_span("recovery", label="Knowledge Recovery"):
            emit("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {execution_query}"})
            recovery = await recover_knowledge_with_skill_fallback(
                kb=kb,
                memory_module=memory_module,
                query=execution_query,
            )
            lab_context = recovery["context"]
            knowledge_hits = recovery["hits"]
            emit("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
    else:
        lab_context = ""
        knowledge_hits = []

    grounding_contract = memory_module.assess_grounding(
        kb,
        knowledge_hits,
        primary_lane=memory_module.primary_lane(kb),
        self_query_claim=self_query.claim_label if self_query.activated else None,
        graph_inference=bool(graph_context.strip()),
    )

    combined_context = merge_context(
        recent_context,
        lab_context,
        self_query.context if self_query.activated else "",
        graph_context,
    )

    model = models["reasoning"]
    try:
        content = await execution_module.run_lab_goal(
            execution_query,
            client=client,
            context=combined_context,
            runner=run_lab_loop,
        )
    except Exception as exc:
        content = format_model_error(exc)
        emit("error", {"message": content})

    return {
        "content": content,
        "model": model,
        "knowledge_hits": knowledge_hits,
        "grounding_contract": grounding_contract,
        "belief_runtime_observations": [
            {
                "source": "lab_execution",
                "kind": "execution_result",
                "reliability": belief_reliability("lab_execution"),
                "summary": (
                    f"content_status={_lab_content_status(content)} "
                    f"grounding_mode={str(grounding_contract.get('mode') or 'unknown').strip()} "
                    f"grounding_confidence={round(float(grounding_contract.get('confidence') or 0.0), 2)} "
                    f"grounding_confidence_bucket={_confidence_bucket(float(grounding_contract.get('confidence') or 0.0))} "
                    f"knowledge_hits={len(knowledge_hits)} "
                    f"graph_inference={str(bool(graph_context.strip())).lower()}"
                ).strip(),
            }
        ],
    }


async def handle_general_answer_branch(
    *,
    message: str,
    retrieval_query: str,
    generation_message: str,
    raw_prior_context: str,
    graph_context: str,
    self_understanding_context: str,
    reasoning_advisory: dict[str, Any],
    intent,
    kb,
    memory_module,
    self_query,
    client,
    models: dict[str, str],
    looks_like_live_news_query,
    build_unverified_news_response,
    pick_chat_response_model,
    build_system_prompt,
    merge_self_context,
    format_grounding_contract,
    merge_reasoning_advisory,
    format_model_error,
    recover_knowledge_with_skill_fallback,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit = event_emitter
    if intent.needs_knowledge:
        with trace_span("recovery", label="Knowledge Recovery"):
            emit("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {retrieval_query}"})
            recovery = await recover_knowledge_with_skill_fallback(
                kb=kb,
                memory_module=memory_module,
                query=retrieval_query,
            )
            context = recovery["context"]
            knowledge_hits = recovery["hits"]
            emit("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
    else:
        context = ""
        knowledge_hits = []

    grounding_contract = memory_module.assess_grounding(
        kb,
        knowledge_hits,
        primary_lane=memory_module.primary_lane(kb),
        self_query_claim=self_query.claim_label if self_query.activated else None,
        graph_inference=bool(graph_context.strip() and intent.mode in {"plan", "causal", "research"}),
    )

    if (
        intent.mode == "research"
        and intent.needs_knowledge
        and looks_like_live_news_query(retrieval_query or message, intent)
        and not knowledge_hits
    ):
        with trace_span("reasoning", label="Reasoning / Response"):
            emit("progress", {"step": "REASONING", "message": "Applying grounding guard for unverified live-news request."})
            content = build_unverified_news_response(retrieval_query)
        model = "grounding_guard"
    else:
        model = pick_chat_response_model(
            message=message,
            intent=intent,
            self_query=self_query,
            prior_context=raw_prior_context,
            models=models,
        )
        generation_message = tighten_generation_message_for_gemma4(
            user_message=message,
            generation_message=generation_message,
            model=model,
            intent=intent,
        )
        system_prompt = build_system_prompt(
            intent.mode,
            context,
            graph_context,
            merge_self_context(
                self_query.context if self_query.activated else "",
                self_understanding_context,
            ),
            format_grounding_contract(grounding_contract),
        )
        system_prompt = merge_reasoning_advisory(system_prompt, reasoning_advisory)
        if (
            intent.mode == "chat"
            and not str(self_query.context if self_query.activated else "").strip()
            and not str(self_understanding_context or "").strip()
        ):
            generation_message, system_prompt = embed_inline_context_for_gemma4(
                generation_message=generation_message,
                system_prompt=system_prompt,
                model=model,
                raw_prior_context=raw_prior_context,
            )
        try:
            with trace_span("reasoning", label="Reasoning / Response"):
                emit("progress", {"step": "REASONING", "message": f"Generating response using {model}..."})
                content = await client.generate(
                    generation_message,
                    model=model,
                    system_prompt=system_prompt,
                    temperature=0.2,
                    timeout=client.settings.ollama_generation_timeout,
                )
                model = str(getattr(client, "last_model_used", "") or model)
        except Exception as exc:
            content = format_model_error(exc)
            emit("error", {"message": content})

    return {
        "content": content,
        "model": model,
        "knowledge_hits": knowledge_hits,
        "context": context,
        "grounding_contract": grounding_contract,
    }


def finalize_kernel_turn(
    *,
    history,
    memory_module,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    intent,
    control: dict[str, Any],
    content: str,
    model: str,
    desktop_plan,
    desktop_tool_result,
    surface_decision,
    self_query,
    reasoning_escalation: dict[str, Any],
    reasoning_advisory: dict[str, Any],
    belief_summary: dict[str, Any] | None,
    grounding_contract: dict[str, Any],
    knowledge_hits: list[Any],
    kb,
    desktop_pending_action,
    routing_snapshot=None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit = event_emitter
    surface_payload = dict(getattr(surface_decision, "to_metadata", lambda: {})() or {})
    turn_routing_payload = routing_snapshot.to_result_dict() if routing_snapshot is not None else None
    if routing_snapshot is not None:
        routing_snapshot.apply_cost_tier(message=message, intent_complexity=getattr(intent, "complexity", None))
        turn_routing_payload = routing_snapshot.to_result_dict()
    runtime_extra_observations = []
    if str(control.get("action") or "").strip() == "execute_in_lab":
        runtime_extra_observations.append(
            {
                "source": "lab_execution",
                "kind": "execution_result",
                "reliability": belief_reliability("lab_execution"),
                "summary": (
                    f"content_status={_lab_content_status(content)} "
                    f"grounding_mode={str(grounding_contract.get('mode') or 'unknown').strip()} "
                    f"grounding_confidence={round(float(grounding_contract.get('confidence') or 0.0), 2)} "
                    f"grounding_confidence_bucket={_confidence_bucket(float(grounding_contract.get('confidence') or 0.0))} "
                    f"knowledge_hits={len(knowledge_hits)}"
                ).strip(),
            }
        )
    runtime_extra_observations.extend(_grounding_contract_observations(grounding_contract))
    belief_summary = extend_belief_summary(belief_summary, extra_observations=runtime_extra_observations)
    turn_result_contract = build_turn_result_contract(
        content=content,
        model=model,
        intent_mode=str(getattr(intent, "mode", "") or ""),
        intent_label=str(getattr(intent, "intent", "") or ""),
        control_mode=str(control.get("control_mode") or ""),
        control_action=str(control.get("action") or ""),
        routing_snapshot=routing_snapshot,
        knowledge_hits_count=len(knowledge_hits),
    )
    assistant_meta = {
        "mode": intent.mode,
        "intent": intent.intent,
        "control_mode": control["control_mode"],
        "action": control["action"],
        "reasoning_would_escalate": reasoning_escalation["should_escalate"],
        "reasoning_escalation_reason": reasoning_escalation["reason"],
        "reasoning_target_role": reasoning_escalation["target_role"],
        "reasoning_advisory_used": reasoning_advisory["used"],
        "session_id": session_id or "default",
        "turn_note": turn_note,
        **surface_payload,
    }
    if belief_summary:
        assistant_meta["belief_summary"] = belief_summary
    if turn_routing_payload is not None:
        assistant_meta["turn_routing"] = turn_routing_payload
    assistant_meta["turn_result"] = turn_result_contract
    if desktop_plan.matched:
        assistant_meta["desktop_action"] = {
            "intent": desktop_plan.intent,
            "summary": desktop_plan.summary,
            "subject": desktop_plan.subject,
            "canonical_target": desktop_plan.canonical_target,
            "auto_execute": desktop_plan.auto_execute,
            "tool_status": (desktop_tool_result or {}).get("status"),
        }
    pending_action = control.get("pending_action") or desktop_pending_action(desktop_plan, desktop_tool_result)
    if pending_action:
        assistant_meta["pending_action"] = pending_action
    runtime_control_mode = _guarded_runtime_control_mode(
        control_mode=str(control.get("control_mode") or ""),
        belief_summary=belief_summary,
        pending_action=pending_action,
    )
    assistant_meta["control_mode"] = runtime_control_mode
    belief_policy_summary = evaluate_belief_policy(
        belief_summary=belief_summary,
        control_mode=runtime_control_mode,
        pending_action=pending_action,
        action=str(control.get("action") or ""),
        action_surface=str(surface_payload.get("action_surface") or ""),
    )
    belief_policy_analytics = summarize_belief_policy_analytics(belief_policy_summary)
    assistant_meta["belief_policy_summary"] = belief_policy_summary
    assistant_meta["belief_policy_analytics"] = belief_policy_analytics
    memory_module.save_history_message(history, "assistant", content, meta=assistant_meta)
    record_belief_calibration_event(
        belief_summary=belief_summary,
        belief_policy_summary=belief_policy_summary,
        belief_policy_analytics=belief_policy_analytics,
        session_id=session_id,
        action=str(control.get("action") or ""),
        control_mode=runtime_control_mode,
    )

    result = {
        "content": content,
        "model": model,
        "mode": intent.mode,
        "control_mode": runtime_control_mode,
        "action": control["action"],
        "intent": intent.intent,
        "complexity": intent.complexity,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "pending_action": pending_action,
        "desktop_action": {
            "matched": desktop_plan.matched,
            "intent": desktop_plan.intent,
            "summary": desktop_plan.summary,
            "subject": desktop_plan.subject,
            "auto_execute": desktop_plan.auto_execute,
            "tool_status": (desktop_tool_result or {}).get("status"),
        }
        if desktop_plan.matched
        else None,
        "self_query_type": self_query.query_type if self_query.activated else None,
        "reasoning_escalation": reasoning_escalation,
        "reasoning_advisory": reasoning_advisory,
        "belief_summary": belief_summary,
        "belief_policy_summary": belief_policy_summary,
        "belief_policy_analytics": belief_policy_analytics,
        "grounding": grounding_contract,
        **surface_payload,
        **({"turn_routing": turn_routing_payload} if turn_routing_payload is not None else {}),
        "turn_result": turn_result_contract,
        "knowledge_hits": [{"path": hit.path, "zone": hit.zone, "source": hit.source, "score": hit.score} for hit in knowledge_hits],
    }
    emit(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "control_mode": runtime_control_mode,
            "action": control["action"],
            "intent": intent.intent,
            "model": model,
            "session_id": session_id or "default",
            "turn_note_last_mode": turn_note.get("last_mode"),
            "turn_note_open_loop": turn_note.get("open_loop"),
            "knowledge_hits": len(knowledge_hits),
            "self_query_type": self_query.query_type if self_query.activated else None,
            "reasoning_would_escalate": reasoning_escalation["should_escalate"],
            "reasoning_escalation_reason": reasoning_escalation["reason"],
            "reasoning_target_role": reasoning_escalation["target_role"],
            "reasoning_latency_ms": reasoning_advisory["latency_ms"],
            "reasoning_advisory_used": reasoning_advisory["used"],
            "reasoning_model": reasoning_advisory.get("model"),
            "reasoning_error": reasoning_advisory.get("error"),
            "belief_summary": belief_summary or {},
            "belief_policy_summary": belief_policy_summary,
            "belief_policy_analytics": belief_policy_analytics,
            "intent_confidence_score": intent.confidence,
            "knowledge_conflict_score": memory_module.knowledge_conflict_score(kb),
            "answer_confidence_mode": grounding_contract.get("mode"),
            "answer_confidence_score": grounding_contract.get("confidence"),
            "execution_failure_reason": content if "failed" in content.lower() else None,
            **surface_payload,
            **({"turn_routing": turn_routing_payload} if turn_routing_payload is not None else {}),
            "turn_result_status": turn_result_contract.get("status"),
            "turn_result_retryable": turn_result_contract.get("retryable"),
        },
    )
    emit(
        "belief_policy_evaluated",
        {
            "message": message,
            "session_id": session_id or "default",
            "intent": intent.intent,
            "control_mode": runtime_control_mode,
            "action": control["action"],
            "belief_policy_summary": belief_policy_summary,
            "belief_policy_analytics": belief_policy_analytics,
            **surface_payload,
        },
    )
    record_routing_outcome(
        message=message,
        entry_module=surface_payload.get("entry_module"),
        action_surface=surface_payload.get("action_surface"),
        session_id=session_id,
    )
    return result


def _guarded_runtime_control_mode(*, control_mode: str, belief_summary: dict[str, Any] | None, pending_action) -> str:
    resolved_control_mode = str(control_mode or "chat").strip() or "chat"
    if resolved_control_mode == "experiment":
        return "experiment"
    if pending_action:
        return "critical"
    summary = dict(belief_summary or {})
    task_type = str(summary.get("task_type") or "").strip()
    recommended_action = str(dict(summary.get("decision") or {}).get("recommended_action") or "").strip()
    if recommended_action == "fail_closed":
        return "fail_closed"
    if task_type == "web_research" and recommended_action == "fetch_more":
        return "fetch_more"
    if task_type == "office_side_effect" and recommended_action == "ask_confirm":
        return "critical"
    return resolved_control_mode


def _grounding_contract_observations(grounding_contract: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = dict(grounding_contract or {})
    if not payload:
        return []
    confidence = float(payload.get("confidence") or 0.0)
    return [
        {
            "source": "grounding_contract",
            "kind": "answer_grounding",
            "reliability": belief_reliability("grounding_contract"),
            "summary": (
                f"mode={str(payload.get('mode') or 'unknown').strip()} "
                f"confidence={round(confidence, 2)} "
                f"confidence_bucket={_confidence_bucket(confidence)} "
                f"primary_lane={str(payload.get('primary_lane') or 'unknown').strip()}"
            ).strip(),
        }
    ]


def _lab_content_status(content: str) -> str:
    normalized = str(content or "").strip().lower()
    if any(token in normalized for token in ("failed", "error", "khong the", "không thể")):
        return "failed"
    if any(token in normalized for token in ("improved", "thanh cong", "thành công", "hoan tat", "hoàn tất", "done")):
        return "completed"
    return "completed" if normalized else "unknown"


def _confidence_bucket(confidence: float) -> str:
    if confidence >= 0.85:
        return "high"
    if confidence >= 0.6:
        return "medium"
    return "low"
