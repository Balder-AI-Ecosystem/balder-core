from __future__ import annotations
import re

from typing import Any

from ecosystem.kernel.intent import IntentDecision
from ecosystem.kernel.utils.text import normalize_for_control as _normalize_for_control
from ecosystem.kernel.utils.text import normalize_for_match as _normalize_for_match
from ecosystem.domains.desktop_control import ToolActionRequest
from ecosystem.runtime.kernel_control_stage import (
    _build_generation_message,
    _build_turn_note,
    _build_unverified_news_response,
    _effective_retrieval_query,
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
)


_VAGUE_VI_FOLLOWUP_RE = re.compile(
    r"^(the\s+nao|nhu\s+the\s+nao|ra\s+sao|sao\s+roi|roi\s+sao|the\s+thi\s+sao|thi\s+sao|"
    r"ok\s+chua|duoc\s+chua|xong\s+chua|cai\s+gi|gi\s+vay|la\s+gi|ai\s+vay|"
    r"dau\s+vay|khi\s+nao)(\s|$)|"
    r"^(cai\s+(do|nay|kia))(\s|$)",
    re.IGNORECASE,
)


def _looks_like_short_vague_followup_vi(message: str) -> bool:
    """Vietnamese short follow-ups that tend to make Gemma4 ramble without an explicit cap."""
    normalized = _normalize_for_control(message)
    if not normalized or len(normalized) > 48:
        return False
    if len(normalized.split()) > 8:
        return False
    return bool(_VAGUE_VI_FOLLOWUP_RE.search(normalized))


def tighten_generation_message_for_gemma4(
    *,
    user_message: str,
    generation_message: str,
    model: str,
    intent: IntentDecision,
) -> str:
    """Append a one-line brevity contract for Gemma4 on short chat follow-ups."""
    if not str(model).strip().lower().startswith("gemma4"):
        return generation_message
    if str(intent.mode or "") != "chat":
        return generation_message
    if str(intent.complexity or "") == "high":
        return generation_message
    um = str(user_message or "").strip()
    if not (
        _looks_like_contextual_reply(um)
        or _looks_like_short_vague_followup_vi(um)
    ):
        return generation_message
    suffix = (
        "\n\nBRIEF_VI: Tra loi tieng Viet ngan: toi da 2-4 cau (hoac 5-8 dong) "
        "cho phan thich; khong tieu de markdown, khong muc luc, khong tom tat dai."
    )
    if "BRIEF_VI:" in generation_message:
        return generation_message
    return f"{generation_message.rstrip()}{suffix}"


def embed_inline_context_for_gemma4(
    *,
    generation_message: str,
    system_prompt: str,
    model: str,
    raw_prior_context: str = "",
) -> tuple[str, str]:
    """Embed system-prompt context inline for Gemma4 so it is not dropped.

    Gemma4 performs poorly with the ``[SYSTEM]`` wrapper but understands
    inline context very well.  This function takes the context that would
    normally be in the system prompt and weaves it directly into the
    generation message.

    Returns ``(new_generation_message, new_system_prompt)`` where
    ``new_system_prompt`` is always ``""`` for Gemma4 models (the content
    has been moved into the prompt).  For non-Gemma4 models the inputs
    are returned unchanged.
    """
    if not str(model or "").strip().lower().startswith("gemma4"):
        return generation_message, system_prompt
    if not system_prompt or not system_prompt.strip():
        return generation_message, ""

    # Extract structured sections from the system prompt.
    sections: list[str] = []

    # 1. Identity & behaviour rules — keep a compact version.
    sections.append(
        "Ban la JARVIS, tro ly AI cuc bo tu dong. "
        "Luon tra loi bang tieng Viet, ngan gon, dung trong tam. "
        "Uu tien kien thuc local, khong tuong tuong thong tin."
    )

    # 2. Knowledge context
    kc = _extract_section(system_prompt, "KNOWLEDGE_CONTEXT")
    if kc:
        sections.append(f"[KNOWLEDGE_CONTEXT]\n{kc}")

    # 3. Self-model context
    sc = _extract_section(system_prompt, "SELF_MODEL_CONTEXT")
    if sc:
        sections.append(f"[SELF_MODEL_CONTEXT]\n{sc}")

    # 4. Graph context
    gc = _extract_section(system_prompt, "GRAPH_CONTEXT")
    if gc:
        sections.append(f"[GRAPH_CONTEXT]\n{gc}")

    # 5. Grounding contract
    ag = _extract_section(system_prompt, "ANSWER_GROUNDING_CONTRACT")
    if ag:
        sections.append(f"[GROUNDING]\n{ag}")

    # 6. Deep-reasoning advisory (appended by merge_reasoning_advisory)
    ra = _extract_section(system_prompt, "DEEP_REASONING_ADVISORY")
    if ra:
        sections.append(f"[REASONING_ADVISORY]\n{ra}")

    # 7. Recent chat context (if not already in generation_message)
    if raw_prior_context and "RECENT_ASSISTANT_MESSAGE" not in generation_message:
        sections.append(f"[RECENT_CONTEXT]\n{raw_prior_context.strip()}")

    if not sections:
        return generation_message, ""

    inline_context = "\n\n".join(sections)
    new_prompt = f"{inline_context}\n\n[USER_MESSAGE]\n{generation_message}"
    return new_prompt, ""


def _extract_section(text: str, header: str) -> str:
    """Pull text between ``[HEADER]`` and the next ``[`` or end of string."""
    marker = f"[{header}]"
    idx = text.find(marker)
    if idx < 0:
        return ""
    start = idx + len(marker)
    # Find the next section marker or end
    next_bracket = text.find("\n[", start)
    if next_bracket < 0:
        segment = text[start:]
    else:
        segment = text[start:next_bracket]
    return segment.strip()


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
        if getattr(plan, "subject", "") == "browser_observe":
            observed_target = str(evidence.get("observed_url") or evidence.get("target") or canonical_target).strip()
            window_title = str(evidence.get("window_title") or "").strip()
            observed_label = observed_target or "browser hien tai"
            prefix = f"Da quan sat `{observed_label}`"
            if window_title:
                prefix += f" trong window `{window_title}`"
            observed_summary = str(evidence.get("summary") or "").strip()
            visible_text = str(evidence.get("visible_text") or "").strip()
            if observed_summary:
                return f"{prefix}. {observed_summary}"
            if visible_text:
                return f"{prefix}. Noi dung nhin thay: {visible_text[:400]}"
            return f"{prefix}, nhung chua trich xuat duoc noi dung ro rang."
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
