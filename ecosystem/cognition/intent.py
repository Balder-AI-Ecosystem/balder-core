from dataclasses import asdict, dataclass
from typing import Any

from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles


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


INTENT_SYSTEM_PROMPT = """You are the intent router for a local autonomous AI system.

Use Gemma 4 E2B strengths:
- infer user intent
- infer task complexity
- decide whether local knowledge retrieval is needed
- decide whether the user is asking for planning or execution

Return JSON only using this schema:
{
  "mode": "chat|research|plan|execute",
  "intent": "short_snake_case_label",
  "complexity": "low|medium|high",
  "needs_knowledge": true,
  "needs_execution": false,
  "refined_query": "clean query for retrieval",
  "answer_model": "fast|reasoning",
  "confidence": 0.0
}
"""


def analyze_intent(message: str, client: LLMClient | None = None) -> IntentDecision:
    llm = client or LLMClient()
    models = get_model_roles()
    try:
        raw = llm.generate(
            message,
            model=models["intent"],
            system_prompt=INTENT_SYSTEM_PROMPT,
            json_format=True,
            temperature=0.0,
            timeout=60,
        )
        data = llm.parse_json(raw)
        return IntentDecision(
            mode=_pick(data.get("mode"), {"chat", "research", "plan", "execute"}, "chat"),
            intent=str(data.get("intent") or "general_chat"),
            complexity=_pick(data.get("complexity"), {"low", "medium", "high"}, "medium"),
            needs_knowledge=bool(data.get("needs_knowledge")),
            needs_execution=bool(data.get("needs_execution")),
            refined_query=str(data.get("refined_query") or message),
            answer_model=_pick(data.get("answer_model"), {"fast", "reasoning"}, "reasoning"),
            confidence=float(data.get("confidence") or 0.0),
        )
    except Exception:
        return fallback_intent(message)


def fallback_intent(message: str) -> IntentDecision:
    lowered = message.lower()
    research_words = {"research", "benchmark", "compare", "docs", "documentation"}
    plan_words = {"plan", "architecture", "design", "refactor", "structure"}
    exec_words = {"run", "execute", "delete", "remove", "write", "edit"}

    if any(word in lowered for word in plan_words):
        mode = "plan"
        intent = "architecture_planning"
        answer_model = "reasoning"
    elif any(word in lowered for word in research_words):
        mode = "research"
        intent = "knowledge_lookup"
        answer_model = "reasoning"
    elif any(word in lowered for word in exec_words):
        mode = "execute"
        intent = "workspace_action"
        answer_model = "reasoning"
    else:
        mode = "chat"
        intent = "general_chat"
        answer_model = "fast"

    complexity = "high" if any(word in lowered for word in {"architecture", "system", "ecosystem"}) else "medium"
    return IntentDecision(
        mode=mode,
        intent=intent,
        complexity=complexity,
        needs_knowledge=mode in {"research", "plan"},
        needs_execution=mode == "execute",
        refined_query=message,
        answer_model=answer_model,
        confidence=0.45,
    )


def _pick(value: Any, allowed: set[str], fallback: str) -> str:
    if isinstance(value, str) and value in allowed:
        return value
    return fallback
