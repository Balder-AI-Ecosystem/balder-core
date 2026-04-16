from __future__ import annotations

import asyncio
from dataclasses import dataclass
import re
import unicodedata

from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles


CAPSULE_SYSTEM_PROMPT = """You are a contextual meaning resolver for Vietnamese chat turns.

Use the provided context capsule as the primary grounding source.
Do not answer the user. Infer what the latest user turn means in this conversation.

Return JSON only using this schema:
{
  "meaning": "new_request|approve_previous_action|continue_previous_discussion|decline_previous_action|provide_short_answer|ambiguous",
  "rewritten_message": "rewrite the latest user turn into a standalone instruction/question that preserves the real conversational meaning",
  "semantic_target": "short phrase describing the real task or target of the turn",
  "confidence": 0.0
}
"""
CAPSULE_TAGGED_PROMPT = """You are a contextual meaning resolver for Vietnamese chat turns.

Use the provided context capsule as the primary grounding source.
Do not answer the user. Infer what the latest user turn means in this conversation.

Return exactly this tag-based format:
<meaning>new_request|approve_previous_action|continue_previous_discussion|decline_previous_action|provide_short_answer|ambiguous</meaning>
<rewritten_message>standalone rewrite</rewritten_message>
<semantic_target>short phrase</semantic_target>
<confidence>0.0</confidence>
"""

CAPSULE_TIMEOUT_SECONDS = 20
ALLOWED_MEANINGS = {
    "new_request",
    "approve_previous_action",
    "continue_previous_discussion",
    "decline_previous_action",
    "provide_short_answer",
    "ambiguous",
}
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
    "uhm",
    "um",
}
CONTEXTUAL_REPLY_PHRASES = (
    "ok ban lam di",
    "ok ban hanh dong di",
    "ban hanh dong di",
    "ban lam di",
    "tiep phan do",
    "trien khai tiep",
    "lam tiep di",
    "dung roi",
    "duoc lam tiep di",
    "dung roi tiep",
    "tiep phan benchmark",
    "khoi nhe",
    "khoi nha",
)
CONFIRMATION_PREFIXES = (
    "ok",
    "oke",
    "okay",
    "ok ban lam di",
    "ban lam di",
    "ok ban hanh dong di",
    "ban hanh dong di",
    "do it",
)
CONFIRMATION_FILLERS = {"a", "ha", "nha", "nhe", "roi", "thoi"}


@dataclass
class ContextCapsule:
    latest_user_turn: str
    last_substantive_user_request: str
    recent_assistant_message: str
    pending_action_summary: str
    pending_action_mode: str
    semantic_target: str

    def render(self) -> str:
        return "\n".join(
            [
                f"latest_user_turn={self.latest_user_turn}",
                f"last_substantive_user_request={self.last_substantive_user_request}",
                f"recent_assistant_message={self.recent_assistant_message}",
                f"pending_action_summary={self.pending_action_summary}",
                f"pending_action_mode={self.pending_action_mode}",
                f"semantic_target={self.semantic_target}",
            ]
        )


@dataclass
class CapsuleMeaning:
    meaning: str
    rewritten_message: str
    semantic_target: str
    confidence: float


def build_context_capsule(message: str, *, context: str = "") -> ContextCapsule:
    latest_user_turn = str(message or "").strip()
    lines = [line.strip() for line in context.splitlines() if line.strip()]
    recent_assistant_message = ""
    substantive_users: list[str] = []

    for line in lines:
        upper = line.upper()
        if upper.startswith("ASSISTANT:"):
            recent_assistant_message = line.split(":", 1)[1].strip()
        elif upper.startswith("USER:"):
            content = line.split(":", 1)[1].strip()
            if content and not _looks_like_contextual_reply(content):
                substantive_users.append(content)

    last_substantive_user_request = substantive_users[-1] if substantive_users else ""
    pending_action_summary, pending_action_mode = _infer_pending_action(
        recent_assistant_message=recent_assistant_message,
        last_substantive_user_request=last_substantive_user_request,
    )
    semantic_target = pending_action_summary or last_substantive_user_request or recent_assistant_message

    return ContextCapsule(
        latest_user_turn=latest_user_turn,
        last_substantive_user_request=last_substantive_user_request,
        recent_assistant_message=recent_assistant_message,
        pending_action_summary=pending_action_summary,
        pending_action_mode=pending_action_mode,
        semantic_target=semantic_target,
    )


async def resolve_with_context_capsule(
    message: str,
    *,
    context: str = "",
    client: LLMClient | None = None,
    forced_model: str | None = None,
) -> CapsuleMeaning:
    capsule = build_context_capsule(message, context=context)
    llm = client or LLMClient()
    models = get_model_roles()
    model_to_use = forced_model or models["intent"]

    if not context or not _looks_like_contextual_reply(message):
        target = capsule.semantic_target or str(message).strip()
        return CapsuleMeaning(
            meaning="new_request",
            rewritten_message=str(message).strip(),
            semantic_target=target,
            confidence=0.9,
        )

    quick = _quick_capsule_meaning(capsule)
    if quick is not None:
        return quick

    system_prompt = (
        f"{CAPSULE_SYSTEM_PROMPT}\n"
        f"[CONTEXT_CAPSULE]\n{capsule.render()}\n"
        f"[LATEST_USER_TURN]\n{message}\n"
    )
    try:
        raw = await asyncio.wait_for(
            llm.generate(
                message,
                model=model_to_use,
                system_prompt=system_prompt,
                json_format=True,
                temperature=0.0,
                timeout=CAPSULE_TIMEOUT_SECONDS,
            ),
            timeout=CAPSULE_TIMEOUT_SECONDS + 5,
        )
        data = llm.parse_json(raw)
        return CapsuleMeaning(
            meaning=_pick_meaning(data.get("meaning")),
            rewritten_message=str(data.get("rewritten_message") or message),
            semantic_target=str(data.get("semantic_target") or capsule.semantic_target or message),
            confidence=float(data.get("confidence") or 0.0),
        )
    except Exception:
        tagged = await _resolve_capsule_tagged_fallback(
            llm,
            model=model_to_use,
            message=message,
            capsule=capsule,
        )
        if tagged is not None:
            return tagged
        return CapsuleMeaning(
            meaning="ambiguous",
            rewritten_message=str(message).strip(),
            semantic_target=capsule.semantic_target or str(message).strip(),
            confidence=0.35,
        )


def _looks_like_contextual_reply(message: str) -> bool:
    normalized = _normalize_text(message)
    if normalized in SHORT_CONTEXTUAL_REPLIES:
        return True
    if _is_confirmation_only(normalized):
        return True
    if any(phrase in normalized for phrase in CONTEXTUAL_REPLY_PHRASES):
        return True
    tokens = normalized.split()
    if 0 < len(tokens) <= 6 and any(token in SHORT_CONTEXTUAL_REPLIES for token in tokens):
        return True
    return False


def _quick_capsule_meaning(capsule: ContextCapsule) -> CapsuleMeaning | None:
    normalized = _normalize_text(capsule.latest_user_turn)
    target = capsule.semantic_target or capsule.recent_assistant_message
    if normalized in {"khong", "no", "khoi", "khoi nhe", "khoi nha"}:
        return CapsuleMeaning(
            meaning="decline_previous_action",
            rewritten_message=f"User declined the previous request or proposed action: {target}".strip(),
            semantic_target=target,
            confidence=0.85,
        )
    if normalized in {"tiep", "tiep di"} or any(
        phrase in normalized for phrase in ("trien khai tiep", "lam tiep di", "tiep phan do", "dung roi tiep", "tiep phan benchmark")
    ):
        return CapsuleMeaning(
            meaning="continue_previous_discussion",
            rewritten_message=f"Continue the previous task or discussion: {target}".strip(),
            semantic_target=target,
            confidence=0.92,
        )
    if _is_confirmation_only(normalized) and capsule.pending_action_mode in {"experiment", "critical"}:
        return CapsuleMeaning(
            meaning="approve_previous_action",
            rewritten_message=f"Approve and execute the pending action: {capsule.pending_action_summary}".strip(),
            semantic_target=capsule.pending_action_summary,
            confidence=0.92,
        )
    if normalized in {"co", "duoc", "roi", "uh", "u", "uk", "ung", "yes", "uhm", "um"} or any(
        phrase in normalized for phrase in ("duoc lam tiep di", "dung roi", "duoc roi")
    ):
        can_approve = capsule.pending_action_mode in {"experiment", "critical"} and bool(capsule.pending_action_summary)
        meaning = "approve_previous_action" if can_approve else (
            "continue_previous_discussion" if any(phrase in normalized for phrase in ("lam tiep di", "trien khai tiep", "tiep phan do", "dung roi tiep", "tiep phan benchmark")) else "provide_short_answer"
        )
        prefix = "Approve the pending action" if can_approve else "Continue handling the user's request"
        target = capsule.pending_action_summary if can_approve else target
        return CapsuleMeaning(
            meaning=meaning,
            rewritten_message=f"{prefix}: {target}".strip(),
            semantic_target=target,
            confidence=0.84,
        )
    return None


def _infer_pending_action(*, recent_assistant_message: str, last_substantive_user_request: str) -> tuple[str, str]:
    assistant_norm = _normalize_text(recent_assistant_message)
    if not assistant_norm:
        return "", ""
    if any(marker in assistant_norm for marker in ("neu dong y", "ban co muon toi", "minh se", "toi se")):
        if any(marker in assistant_norm for marker in ("lab", "test", "benchmark", "crawler", "sandbox", "thu nghiem")):
            return recent_assistant_message, "experiment"
        if any(marker in assistant_norm for marker in ("sua", "edit", "xoa", "delete", "ghi de", "thay doi")):
            return recent_assistant_message, "critical"
        if last_substantive_user_request:
            return last_substantive_user_request, "chat"
    return "", ""


def _normalize_text(text: str) -> str:
    lowered = str(text or "").lower().strip()
    lowered = lowered.replace("đ", "d").replace("Đ", "D")
    folded = unicodedata.normalize("NFKD", lowered)
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    plain = re.sub(r"[^a-z0-9\s]+", " ", plain)
    return " ".join(plain.split())


def _is_confirmation_only(normalized: str) -> bool:
    if normalized in CONFIRMATION_PREFIXES:
        return True
    tokens = normalized.split()
    if len(tokens) > 6:
        return False
    for prefix in CONFIRMATION_PREFIXES:
        prefix_tokens = prefix.split()
        if tokens[: len(prefix_tokens)] != prefix_tokens:
            continue
        tail = tokens[len(prefix_tokens) :]
        if tail and all(token in CONFIRMATION_FILLERS for token in tail):
            return True
    return False


def _pick_meaning(value: object) -> str:
    if isinstance(value, str) and value in ALLOWED_MEANINGS:
        return value
    return "ambiguous"


async def _resolve_capsule_tagged_fallback(
    llm: LLMClient,
    *,
    model: str,
    message: str,
    capsule: ContextCapsule,
) -> CapsuleMeaning | None:
    system_prompt = (
        f"{CAPSULE_TAGGED_PROMPT}\n"
        f"[CONTEXT_CAPSULE]\n{capsule.render()}\n"
        f"[LATEST_USER_TURN]\n{message}\n"
    )
    try:
        raw = await asyncio.wait_for(
            llm.generate(
                message,
                model=model,
                system_prompt=system_prompt,
                json_format=False,
                temperature=0.0,
                timeout=CAPSULE_TIMEOUT_SECONDS,
            ),
            timeout=CAPSULE_TIMEOUT_SECONDS + 5,
        )
    except Exception:
        return None
    parsed = _parse_tagged_capsule(raw)
    if not parsed:
        return None
    return CapsuleMeaning(
        meaning=_pick_meaning(parsed.get("meaning")),
        rewritten_message=str(parsed.get("rewritten_message") or message).strip(),
        semantic_target=str(parsed.get("semantic_target") or capsule.semantic_target or message).strip(),
        confidence=float(parsed.get("confidence") or 0.0),
    )


def _parse_tagged_capsule(raw: str) -> dict[str, str]:
    text = str(raw or "")
    parsed: dict[str, str] = {}
    for field in ("meaning", "rewritten_message", "semantic_target", "confidence"):
        match = re.search(rf"<{field}>\s*(.*?)\s*</{field}>", text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            parsed[field] = match.group(1).strip()
    return parsed
