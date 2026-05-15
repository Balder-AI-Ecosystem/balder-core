import asyncio
from dataclasses import asdict, dataclass
from typing import Any

from ecosystem.intelligence.llm_serving import LLMClient, get_model_roles
from ecosystem.kernel.constants import (
    CAUSAL_PHRASES,
    CONTEXT_DEPENDENT_CONFIRMATIONS,
    DIRECT_CHAT_PHRASES,
    EVOLUTION_PHRASES,
    EXECUTION_PHRASES,
    FORCED_MODE_PREFIXES,
    HIGH_COMPLEXITY_PHRASES,
    LIVE_NEWS_MARKERS,
    LIVE_NEWS_TOPICS,
    PLAN_PHRASES,
    RESEARCH_PHRASES,
    SHORT_CONTEXTUAL_REPLIES,
)
from ecosystem.kernel.context.context_capsule import resolve_with_context_capsule
from ecosystem.kernel.utils.text import normalize_for_match as _normalize_for_match


@dataclass
class IntentDecision:
    mode: str
    intent: str
    complexity: str
    needs_knowledge: bool
    needs_execution: bool
    refined_query: str
    answer_model: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TurnMeaning:
    meaning: str
    rewritten_message: str
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


INTENT_SYSTEM_PROMPT = """You are the intent router for a local autonomous AI system.

Use Gemma 4 E2B strengths:
- infer user intent
- infer task complexity
- decide whether local knowledge retrieval is needed
- decide whether the user is asking for planning or execution

Return JSON only using this schema:
{
  "mode": "chat|research|plan|execute|causal",
  "intent": "short_snake_case_label (e.g. causal_analysis)",
  "complexity": "low|medium|high",
  "needs_knowledge": true,
  "needs_execution": false,
  "refined_query": "clean query for retrieval",
  "answer_model": "fast|reasoning",
  "confidence": 0.0
}
"""
INTENT_ROUTER_TIMEOUT_SECONDS = 60
MEANING_ROUTER_TIMEOUT_SECONDS = 60


async def analyze_intent(
    message: str,
    client: LLMClient | None = None,
    context: str = "",
    forced_model: str | None = None,
) -> IntentDecision:
    llm = client or LLMClient()
    models = get_model_roles()
    model_to_use = forced_model or models["intent"]

    normalized = _normalize_for_match(message)
    forced_mode, clean_message = _extract_forced_mode(message, normalized)
    meaning = await resolve_turn_meaning(clean_message, context=context, client=llm, forced_model=model_to_use)
    clean_message = meaning.rewritten_message or clean_message
    normalized_clean = _normalize_for_match(clean_message)
    is_evolution = _contains_any(normalized_clean, EVOLUTION_PHRASES)

    if is_evolution:
        forced_mode = "research"
        if len(clean_message.strip()) < 50:
            clean_message = (
                f"{clean_message}. "
                "Diagnose the current system, identify concrete logic gaps, and propose safe fixes."
            )

    quick_decision = quick_intent(clean_message, context=context)
    if quick_decision is not None:
        return _finalize_decision(quick_decision, forced_mode=forced_mode, is_evolution=is_evolution)

    try:
        system_prompt = INTENT_SYSTEM_PROMPT
        if context:
            system_prompt += f"\n[RECENT_CONTEXT]\n{context}\n"
            system_prompt += (
                "If the message is a short confirmation (for example 'ok' or 'do it'), "
                "set refined_query to the concrete task described in the recent context."
            )

        raw = await asyncio.wait_for(
            llm.generate(
                clean_message,
                model=model_to_use,
                system_prompt=system_prompt,
                json_format=True,
                temperature=0.0,
                timeout=INTENT_ROUTER_TIMEOUT_SECONDS,
            ),
            timeout=INTENT_ROUTER_TIMEOUT_SECONDS + 5,
        )
        data = llm.parse_json(raw)
        decision = IntentDecision(
            mode=_pick(data.get("mode"), {"chat", "research", "plan", "execute", "causal"}, "chat"),
            intent=str(data.get("intent") or "general_chat"),
            complexity=_pick(data.get("complexity"), {"low", "medium", "high"}, "medium"),
            needs_knowledge=bool(data.get("needs_knowledge")),
            needs_execution=bool(data.get("needs_execution")),
            refined_query=str(data.get("refined_query") or clean_message),
            answer_model=_pick(data.get("answer_model"), {"fast", "reasoning"}, "reasoning"),
            confidence=float(data.get("confidence") or 0.0),
        )
        return _finalize_decision(decision, forced_mode=forced_mode, is_evolution=is_evolution)
    except Exception:
        decision = fallback_intent(clean_message if forced_mode else message)
        return _finalize_decision(decision, forced_mode=forced_mode, is_evolution=is_evolution)


async def resolve_turn_meaning(
    message: str,
    *,
    context: str = "",
    client: LLMClient | None = None,
    forced_model: str | None = None,
) -> TurnMeaning:
    result = await resolve_with_context_capsule(
        message,
        context=context,
        client=client,
        forced_model=forced_model,
    )
    return TurnMeaning(
        meaning=result.meaning,
        rewritten_message=result.rewritten_message,
        confidence=result.confidence,
    )


def fallback_intent(message: str) -> IntentDecision:
    normalized = _normalize_for_match(message)
    is_evolution = _contains_any(normalized, EVOLUTION_PHRASES)

    if _contains_any(normalized, PLAN_PHRASES):
        mode = "plan"
        intent = "architecture_planning"
        answer_model = "reasoning"
    elif is_evolution:
        mode = "research"
        intent = "internal_evolution"
        answer_model = "reasoning"
    elif _contains_any(normalized, RESEARCH_PHRASES):
        mode = "research"
        intent = "knowledge_lookup"
        answer_model = "reasoning"
    elif _contains_any(normalized, EXECUTION_PHRASES):
        mode = "execute"
        intent = "workspace_action"
        answer_model = "reasoning"
    elif _contains_any(normalized, CAUSAL_PHRASES):
        mode = "causal"
        intent = "causal_analysis"
        answer_model = "reasoning"
    else:
        mode = "chat"
        intent = "general_chat"
        answer_model = "fast"

    complexity = "high" if is_evolution or _contains_any(normalized, HIGH_COMPLEXITY_PHRASES) else "medium"
    return IntentDecision(
        mode=mode,
        intent=intent,
        complexity=complexity,
        needs_knowledge=mode in {"research", "plan", "causal"},
        needs_execution=mode == "execute",
        refined_query=message,
        answer_model=answer_model,
        confidence=0.45,
    )


def quick_intent(message: str, *, context: str = "") -> IntentDecision | None:
    normalized = _normalize_for_match(message)
    if not normalized:
        return IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query=message,
            answer_model="fast",
            confidence=0.9,
        )

    if context and normalized in CONTEXT_DEPENDENT_CONFIRMATIONS:
        return None

    if _looks_like_live_news_request(normalized):
        return IntentDecision(
            mode="research",
            intent="search_ai_news_today",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query=message,
            answer_model="reasoning",
            confidence=0.94,
        )

    if _looks_like_local_diagnosis_request(normalized):
        return IntentDecision(
            mode="causal",
            intent="causal_analysis",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query=message,
            answer_model="fast",
            confidence=0.88,
        )

    if _looks_like_autonomy_control_request(normalized):
        return IntentDecision(
            mode="execute",
            intent="trigger_autonomy_cycle",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=True,
            refined_query=message,
            answer_model="fast",
            confidence=0.9,
        )

    if _contains_any(
        normalized,
        EVOLUTION_PHRASES + PLAN_PHRASES + RESEARCH_PHRASES + EXECUTION_PHRASES + CAUSAL_PHRASES,
    ):
        return None

    if _looks_like_direct_chat_request(normalized):
        return IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query=message,
            answer_model="fast",
            confidence=0.92,
        )

    return None


def _looks_like_direct_chat_request(normalized: str) -> bool:
    if normalized in DIRECT_CHAT_PHRASES:
        return True
    greeting_prefixes = ("chao ", "xin chao ", "hello ", "hi ", "hey ", "alo ")
    if normalized.startswith(greeting_prefixes):
        return not _contains_any(
            normalized,
            EVOLUTION_PHRASES + PLAN_PHRASES + RESEARCH_PHRASES + EXECUTION_PHRASES + CAUSAL_PHRASES,
        )
    if "san sang lam viec" in normalized and len(normalized.split()) <= 14:
        return True
    return False


def _looks_like_local_diagnosis_request(normalized: str) -> bool:
    return (
        "failure registry" in normalized
        or "failure_registry" in normalized
        or "chan doan" in normalized
        or "dinh tuyen sai" in normalized
        or "route sai" in normalized
        or "router sai" in normalized
    )


def _looks_like_autonomy_control_request(normalized: str) -> bool:
    return (
        "autonomy cycle" in normalized
        or "trigger autonomy" in normalized
        or "autonomy run" in normalized
        or "autonomyruncontroller" in normalized
    )


def _finalize_decision(
    decision: IntentDecision,
    *,
    forced_mode: str | None,
    is_evolution: bool,
) -> IntentDecision:
    if forced_mode:
        decision.mode = forced_mode
        decision.needs_knowledge = True
        decision.answer_model = "reasoning"
    if is_evolution:
        decision.intent = "internal_evolution"
        decision.mode = "research"
        decision.complexity = "high"
        decision.needs_knowledge = True
        decision.needs_execution = False
        decision.answer_model = "reasoning"
    return decision


def _contains_any(text: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in text for phrase in phrases)


def _looks_like_live_news_request(normalized: str) -> bool:
    has_topic = any(topic in normalized for topic in LIVE_NEWS_TOPICS)
    has_news = "tin" in normalized or "news" in normalized
    has_recency = any(marker in normalized for marker in LIVE_NEWS_MARKERS) or normalized.startswith("nay ")
    return (has_topic or has_news) and has_recency


def _looks_like_contextual_reply(normalized: str) -> bool:
    if normalized in SHORT_CONTEXTUAL_REPLIES:
        return True
    tokens = normalized.split()
    return 0 < len(tokens) <= 3 and all(token in SHORT_CONTEXTUAL_REPLIES for token in tokens)


def _extract_forced_mode(message: str, normalized: str) -> tuple[str | None, str]:
    for prefix, mode in FORCED_MODE_PREFIXES.items():
        if normalized.startswith(prefix):
            return mode, message.split(":", 1)[1].strip()
    return None, message


def _pick(value: Any, allowed: set[str], fallback: str) -> str:
    if isinstance(value, str) and value in allowed:
        return value
    return fallback
