from __future__ import annotations

import re
import unicodedata
from typing import Any

from ecosystem.cognition.intent import IntentDecision
from ecosystem.execution import ToolActionRequest


CONFIRMATION_ONLY_PREFIXES = (
    "ok",
    "oke",
    "okay",
    "lam di",
    "ban lam di",
    "ok ban lam di",
    "ban hanh dong di",
    "ok ban hanh dong di",
    "do it",
)
CONFIRMATION_FILLERS = {"a", "ha", "nha", "nhe", "roi", "thoi"}
SHORT_CONTEXTUAL_REPLIES = {
    "co",
    "khong",
    "duoc",
    "roi",
    "uh",
    "u",
    "uk",
    "ung",
    "tiep",
    "tiep di",
    "yes",
    "no",
    "ok",
    "oke",
    "okay",
}
SHORT_AFFIRMATIONS = {"co", "duoc", "roi", "uh", "u", "uk", "ung", "yes", "ok", "oke", "okay"}
SHORT_NEGATIONS = {"khong", "no"}
SHORT_CONTINUATIONS = {"tiep", "tiep di"}
EXPERIMENT_EXECUTION_PATTERNS = (
    " run test ",
    " chay test ",
    " hay test ",
    " test giup ",
    " test trong lab ",
    " run benchmark ",
    " chay benchmark ",
    " hay chay benchmark ",
    " tai lai benchmark ",
    " benchmark lai ",
    " kiem thu ",
    " thu nghiem ",
    " thu trong lab ",
    " debug trong lab ",
    " reproduce trong lab ",
    " prove out ",
    " proveout ",
    " soak test ",
)
EXPERIMENT_ACTION_MARKERS = (
    " run ",
    " chay ",
    " test ",
    " benchmark ",
    " kiem thu ",
    " thu nghiem ",
    " thu ",
    " debug ",
    " reproduce ",
    " prove out ",
    " proveout ",
    " soak test ",
)
CRITICAL_ACTION_MARKERS = (
    " sua ",
    " chinh sua ",
    " xoa ",
    " delete ",
    " remove ",
    " write ",
    " viet ",
    " edit ",
    " cap nhat ",
    " doi ten ",
    " ghi de ",
)


def _normalize_for_match(text: str) -> str:
    lowered = text.lower().strip()
    folded = unicodedata.normalize("NFKD", lowered)
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _normalize_for_control(text: str) -> str:
    compact = re.sub(r"[^a-z0-9:]+", " ", _normalize_for_match(text))
    return " ".join(compact.split())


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
            return None
        pending = meta.get("pending_action")
        if not isinstance(pending, dict):
            return None
        summary = str(pending.get("summary") or "").strip()
        control_mode = str(pending.get("control_mode") or "").strip()
        if not summary or control_mode not in {"experiment", "critical"}:
            return None
        return {
            "summary": summary,
            "control_mode": control_mode,
            "intent": str(pending.get("intent") or ""),
        }
    return None


def _looks_like_experiment_request(message: str, intent: IntentDecision) -> bool:
    if _looks_like_terminal_bench_task(message):
        return False
    normalized = _normalize_for_control(message)
    padded = f" {normalized} "
    if normalized.startswith("lab:") or normalized.startswith("evolve:"):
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


def _looks_like_terminal_bench_task(message: str) -> bool:
    normalized = str(message or "").lower().lstrip()
    return normalized.startswith("benchmark_mode: terminal_bench_task")


def _looks_like_contextual_reply(message: str) -> bool:
    normalized = _normalize_for_control(message)
    if normalized in SHORT_CONTEXTUAL_REPLIES:
        return True
    tokens = normalized.split()
    return 0 < len(tokens) <= 3 and all(token in SHORT_CONTEXTUAL_REPLIES for token in tokens)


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


def _format_turn_note(note: dict[str, Any]) -> str:
    if not note:
        return ""
    return (
        "[TURN_NOTE]\n"
        f"current_goal={note.get('current_goal')}\n"
        f"user_intent_hint={note.get('user_intent_hint')}\n"
        f"constraints={'; '.join(str(item) for item in note.get('constraints') or [])}\n"
        f"last_mode={note.get('last_mode')}\n"
        f"open_loop={note.get('open_loop')}\n"
        f"recent_assistant_hint={note.get('recent_assistant_hint')}"
    )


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


def _build_desktop_action_tool_request(plan) -> ToolActionRequest | None:
    if not getattr(plan, "matched", False):
        return None
    adapter_name = str(getattr(plan, "adapter_name", "") or "").strip()
    action = str(getattr(plan, "action", "") or "").strip()
    if not adapter_name or not action:
        return None
    return ToolActionRequest(
        adapter_name=adapter_name,
        action=action,
        target=getattr(plan, "target", None),
        parameters=dict(getattr(plan, "parameters", {}) or {}),
        policy_approved=bool(getattr(plan, "auto_execute", False)),
    )


def _control_for_desktop_action(control: dict[str, Any], plan) -> dict[str, Any]:
    if not getattr(plan, "matched", False):
        return control
    return {
        "control_mode": "chat",
        "action": "desktop_action",
        "execution_query": None,
        "response_override": None,
        "pending_action": None,
    }


def _format_desktop_action_response(plan, tool_result: dict[str, Any]) -> str:
    status = str(tool_result.get("status") or "").strip()
    detail = str(tool_result.get("detail") or "").strip()
    blocked_reason = str(getattr(plan, "blocked_reason", "") or "").strip()
    summary = str(getattr(plan, "summary", "") or "").strip()
    canonical_target = str(getattr(plan, "canonical_target", "") or "").strip()
    evidence = ((tool_result.get("output") or {}).get("evidence") or {})

    if status == "completed":
        if plan.subject in {"youtube", "yt", "browser_url"} or getattr(plan, "intent", "") == "open_browser_url":
            opened_target = str(evidence.get("url") or canonical_target or getattr(plan, "target", "")).strip()
            return f"Da mo trinh duyet toi `{opened_target}`."
        if getattr(plan, "subject", "") == "folder":
            return f"Da mo folder `{canonical_target or getattr(plan, 'target', '')}`."
        if getattr(plan, "subject", "") == "file":
            return f"Da mo file `{canonical_target or getattr(plan, 'target', '')}`."
        if getattr(plan, "subject", "") == "ide":
            workspace = canonical_target or str((getattr(plan, "parameters", {}) or {}).get("args", [""])[0]).strip()
            return f"Da mo IDE cho workspace `{workspace}`."
        if getattr(plan, "subject", "") == "window_focus":
            return f"Da chuyen focus sang cua so `{canonical_target or getattr(plan, 'target', '')}`."
        if getattr(plan, "subject", "") == "window_type":
            return f"Da nhap noi dung vao cua so `{canonical_target or getattr(plan, 'target', '')}`."
        if getattr(plan, "subject", "") == "window_click":
            return f"Da bam `{getattr(plan, 'target', '')}`."
        return detail or summary or "Da thuc thi desktop action."

    if status == "blocked":
        reason = blocked_reason or detail or "Desktop action bi chan."
        target = canonical_target or str(getattr(plan, "target", "") or "").strip()
        if target:
            return f"Khong the thuc hien yeu cau desktop cho `{target}`: {reason}"
        return f"Khong the thuc hien yeu cau desktop: {reason}"

    if status == "failed":
        return f"Mo desktop action that bai: {detail or 'khong co chi tiet loi'}"

    if status == "awaiting_confirmation":
        return (
            "Desktop action nay dang cho xac nhan. Tra loi `ok` de tiep tuc hoac `huy` de bo qua. "
            f"Preview: `{summary or canonical_target or getattr(plan, 'target', '')}`."
        )

    return detail or summary or "Desktop action da duoc xu ly."
