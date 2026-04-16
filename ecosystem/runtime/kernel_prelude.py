from __future__ import annotations

import asyncio

from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_span


def prepare_turn_preflight(
    *,
    message: str,
    history,
    memory_module=None,
    build_turn_note,
    format_turn_note,
    merge_context,
) -> dict:
    if memory_module is None:
        prior_turns = history.list_recent(limit=6)
        raw_prior_context = history.get_recent(limit=6)
        history.save("user", message)
        updated_recent_context = history.get_recent(limit=6)
    else:
        prior_turns = memory_module.list_recent_turns(history, limit=6)
        raw_prior_context = memory_module.recent_context(history, limit=6)
        memory_module.save_history_message(history, "user", message)
        updated_recent_context = memory_module.recent_context(history, limit=6)
    turn_note = build_turn_note(message, prior_turns)
    prior_context = merge_context(raw_prior_context, format_turn_note(turn_note))
    recent_context = merge_context(updated_recent_context, format_turn_note(turn_note))
    return {
        "prior_turns": prior_turns,
        "turn_note": turn_note,
        "raw_prior_context": raw_prior_context,
        "prior_context": prior_context,
        "recent_context": recent_context,
    }


async def run_self_model_prelude(
    *,
    message: str,
    self_router,
    direct_self_query_response,
    event_emitter=emit_event,
    to_thread_runner=asyncio.to_thread,
    trace_factory=trace_span,
) -> dict:
    emit_event = event_emitter
    with trace_factory("self_model", label="Self Model Routing"):
        self_query = await to_thread_runner(self_router.route, message)
        if self_query.activated:
            emit_event(
                "progress",
                {
                    "step": "SELF_MODEL",
                    "message": f"Self-model route: {self_query.query_type} | claim={self_query.claim_label}",
                },
            )
    return {
        "self_query": self_query,
        "direct_self_response": direct_self_query_response(self_query),
    }
