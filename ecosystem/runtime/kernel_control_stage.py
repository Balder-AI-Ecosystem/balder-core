from __future__ import annotations

from typing import Any

from ecosystem.kernel.constants import (
    CANNED_RESPONSES,
    CONFIRMATION_FILLERS,
    CONFIRMATION_ONLY_PREFIXES,
    CRITICAL_ACTION_MARKERS,
    EXPERIMENT_ACTION_MARKERS,
    EXPERIMENT_EXECUTION_PATTERNS,
    SHORT_AFFIRMATIONS,
    SHORT_CONTEXTUAL_REPLIES,
    SHORT_CONTINUATIONS,
    SHORT_NEGATIONS,
)
from ecosystem.kernel.intent import IntentDecision
from ecosystem.kernel.utils.text import normalize_for_control as _normalize_for_control
from ecosystem.kernel.utils.text import normalize_for_match as _normalize_for_match


def _is_confirmation_only(message: str) -> bool:
    normalized = _normalize_for_control(message)
    if not normalized:
        return False
    if normalized in CONFIRMATION_ONLY_PREFIXES:
        return True
    tokens = normalized.split()
    if len(tokens) > 6:
        return False
    for prefix in CONFIRMATION_ONLY_PREFIXES:
        prefix_tokens = prefix.split()
        if tokens[: len(prefix_tokens)] != prefix_tokens:
            continue
        tail = tokens[len(prefix_tokens) :]
        if tail and all(token in CONFIRMATION_FILLERS for token in tail):
            return True
    return False


def _latest_pending_action(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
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
        summary = str(pending.get("summary") or "").strip()
        control_mode = str(pending.get("control_mode") or "").strip()
        if not summary or control_mode not in {"experiment", "critical"}:
            continue
        return {
            "summary": summary,
            "control_mode": control_mode,
            "intent": str(pending.get("intent") or ""),
        }
    return None


def _looks_like_terminal_bench_task(message: str) -> bool:
    normalized = str(message or "").lower().lstrip()
    return normalized.startswith("benchmark_mode: terminal_bench_task")


def _looks_like_contextual_reply(message: str) -> bool:
    normalized = _normalize_for_control(message)
    if normalized in SHORT_CONTEXTUAL_REPLIES:
        return True
    tokens = normalized.split()
    return 0 < len(tokens) <= 3 and all(token in SHORT_CONTEXTUAL_REPLIES for token in tokens)


def _looks_like_experiment_request(message: str, intent: IntentDecision) -> bool:
    if _looks_like_terminal_bench_task(message):
        return False
    normalized = _normalize_for_control(message)
    padded = f" {normalized} "
    if normalized.startswith("lab:") or normalized.startswith("evolve:"):
        return True
    if "lab loop" in normalized or "multi agent lab" in normalized:
        return True
    if any(pattern in padded for pattern in EXPERIMENT_EXECUTION_PATTERNS):
        return True
    if (" trong lab " in padded or " sandbox " in padded or normalized.startswith("lab ")) and any(
        marker in padded for marker in EXPERIMENT_ACTION_MARKERS
    ):
        return True
    if intent.mode in {"research", "execute"} and (" lab " in padded or " sandbox " in padded) and any(
        marker in padded for marker in EXPERIMENT_ACTION_MARKERS
    ):
        return True
    return intent.mode == "research" and normalized.startswith("evolve ")


def _looks_like_critical_request(message: str, intent: IntentDecision) -> bool:
    if _looks_like_terminal_bench_task(message):
        return False
    normalized = _normalize_for_control(message)
    padded = f" {normalized} "
    if intent.mode == "execute":
        return True
    return any(marker in padded for marker in CRITICAL_ACTION_MARKERS)


def _latest_assistant_message(turns: list[dict[str, Any]]) -> str:
    if not isinstance(turns, list):
        return ""
    for item in reversed(turns):
        if item.get("role") == "assistant":
            return str(item.get("content") or "").strip()
    return ""


def _latest_substantive_user_message(turns: list[dict[str, Any]]) -> str:
    if not isinstance(turns, list):
        return ""
    for item in reversed(turns):
        if item.get("role") != "user":
            continue
        content = str(item.get("content") or "").strip()
        if not content or _looks_like_contextual_reply(content):
            continue
        return content
    return ""


def _build_turn_note(message: str, prior_turns: list[dict[str, Any]]) -> dict[str, Any]:
    latest_user = _latest_substantive_user_message(prior_turns)
    latest_assistant = _latest_assistant_message(prior_turns)
    latest_pending = _latest_pending_action(prior_turns)
    last_mode = ""
    open_loop = ""
    if latest_pending:
        last_mode = str(latest_pending.get("control_mode") or "")
        open_loop = str(latest_pending.get("summary") or "")
    elif prior_turns:
        for item in reversed(prior_turns):
            meta = item.get("meta") if isinstance(item, dict) else None
            if isinstance(meta, dict):
                last_mode = str(meta.get("control_mode") or "")
                if last_mode:
                    break
    constraints = ["control_mode gate remains authoritative"]
    if latest_pending:
        constraints.append("pending action requires explicit confirmation")
    if _looks_like_contextual_reply(message):
        constraints.append("resolve short reply against recent context")
    return {
        "current_goal": latest_user or str(message).strip(),
        "user_intent_hint": str(message).strip(),
        "constraints": constraints,
        "last_mode": last_mode or "unknown",
        "open_loop": open_loop,
        "recent_assistant_hint": latest_assistant[:500],
    }


def _effective_retrieval_query(message: str, intent: IntentDecision, prior_turns: list[dict[str, Any]]) -> str:
    refined = str(intent.refined_query or "").strip()
    if refined and not _looks_like_contextual_reply(refined):
        return refined
    if _looks_like_contextual_reply(message):
        prior_user = _latest_substantive_user_message(prior_turns)
        if prior_user:
            return prior_user
    return refined or str(message).strip()


def _build_generation_message(message: str, intent: IntentDecision, prior_turns: list[dict[str, Any]]) -> str:
    user_message = str(message).strip()
    normalized = _normalize_for_control(user_message)
    if not _looks_like_contextual_reply(user_message):
        return user_message
    recent_assistant = _latest_assistant_message(prior_turns)
    prior_user = _latest_substantive_user_message(prior_turns)
    if normalized in SHORT_AFFIRMATIONS:
        lead = "The user confirmed or approved the previous discussion."
    elif normalized in SHORT_NEGATIONS:
        lead = "The user declined or rejected the previous discussion."
    elif normalized in SHORT_CONTINUATIONS:
        lead = "The user wants to continue the previous discussion or action."
    else:
        lead = "Resolve the current short user reply using the recent chat context."
    parts = [lead, f"CURRENT_USER_REPLY: {user_message}"]
    if prior_user:
        parts.append(f"PREVIOUS_USER_REQUEST: {prior_user}")
    if recent_assistant:
        parts.append(f"RECENT_ASSISTANT_MESSAGE: {recent_assistant}")
    parts.append(f"ROUTER_INTENT: {intent.intent}")
    return "\n".join(parts)


def _looks_like_live_news_query(message: str, intent: IntentDecision) -> bool:
    normalized = _normalize_for_control(message)
    if not normalized:
        return False
    if "ai_news" in str(intent.intent or "") or "news" in str(intent.intent or ""):
        return True
    news_topics = (" ai ", " tri tue nhan tao ", " tin ", " news ")
    realtime_markers = (
        " nay ",
        " hom nay ",
        " moi nhat ",
        " tin moi ",
        " tin tuc ",
        " vua moi ",
        " moi ko ",
        " moi khong ",
        " today ",
        " latest ",
        " breaking ",
    )
    padded = f" {normalized} "
    has_topic = any(topic in padded for topic in news_topics)
    has_recency = any(marker in padded for marker in realtime_markers)
    return has_topic and has_recency


def _build_unverified_news_response(retrieval_query: str) -> str:
    query = str(retrieval_query or "").strip() or "chu de nay"
    return (
        "Hien tai JARVIS khong co feed news real-time va cung khong tim thay evidence local du moi "
        f"de xac nhan thong tin `{query}`. "
        "Toi se khong tu tong hop tin moi khi khong co nguon kiem chung. "
        "Neu can, toi co the:\n"
        "1. kiem tra lai knowledge local hien co\n"
        "2. doc tai lieu/thu muc cu the trong repo\n"
        "3. cho ban mot prompt truy van web de ban tu xac minh ben ngoai"
    )


def _normalize_control_decision(
    *,
    message: str,
    intent: IntentDecision,
    prior_turns: list[dict[str, Any]],
) -> dict[str, Any]:
    if intent.mode == "chat" and intent.complexity == "low" and not prior_turns:
        normalized_msg = _normalize_for_match(message)
        canned = CANNED_RESPONSES.get(normalized_msg)
        if canned:
            return {
                "control_mode": "chat",
                "action": "answer",
                "execution_query": None,
                "response_override": canned,
                "pending_action": None,
            }
        if _looks_like_fast_greeting(normalized_msg):
            return {
                "control_mode": "chat",
                "action": "answer",
                "execution_query": None,
                "response_override": "Chao ban, JARVIS da san sang. Ban can toi xu ly viec gi tiep?",
                "pending_action": None,
            }

    pending_action = _latest_pending_action(prior_turns)
    if _is_confirmation_only(message):
        if pending_action:
            summary = str(pending_action.get("summary") or intent.refined_query or message).strip()
            if pending_action.get("control_mode") == "experiment":
                return {
                    "control_mode": "experiment",
                    "action": "execute_in_lab",
                    "execution_query": summary,
                    "response_override": None,
                    "pending_action": None,
                }
            return {
                "control_mode": "critical",
                "action": "confirm_required",
                "execution_query": None,
                "response_override": (
                    "Yeu cau nay van nam o lane critical. "
                    f"Hay xac nhan ro hanh dong can lam: `{summary}`."
                ),
                "pending_action": pending_action,
            }
        return {
            "control_mode": "chat",
            "action": "answer",
            "execution_query": None,
            "response_override": (
                "Minh chua co hanh dong cu the nao dang cho xac nhan. "
                "Neu muon minh thuc thi, hay noi ro viec can lam."
            ),
            "pending_action": None,
        }
    if _looks_like_experiment_request(message, intent):
        return {
            "control_mode": "experiment",
            "action": "execute_in_lab",
            "execution_query": str(intent.refined_query or message).strip(),
            "response_override": None,
            "pending_action": None,
        }
    if _looks_like_critical_request(message, intent):
        summary = str(intent.refined_query or message).strip()
        return {
            "control_mode": "critical",
            "action": "confirm_required",
            "execution_query": None,
            "response_override": (
                "Yeu cau nay co side effect len core runtime hoac repo workspace. "
                f"JARVIS se khong tu execute trong chat. Hay xac nhan ro hanh dong can lam: `{summary}`."
            ),
            "pending_action": {
                "summary": summary,
                "control_mode": "critical",
                "intent": intent.intent,
            },
        }
    if intent.mode == "plan":
        return {
            "control_mode": "chat",
            "action": "plan",
            "execution_query": None,
            "response_override": None,
            "pending_action": None,
        }
    return {
        "control_mode": "chat",
        "action": "answer",
        "execution_query": None,
        "response_override": None,
        "pending_action": None,
    }


def _looks_like_fast_greeting(normalized: str) -> bool:
    if normalized.startswith(("chao ", "xin chao ", "hello ", "hi ", "hey ", "alo ")):
        return True
    return "san sang lam viec" in normalized and len(normalized.split()) <= 14