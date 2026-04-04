import asyncio

from ecosystem.cognition.intent import analyze_intent
from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles
from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.observability.events import emit_event


def _build_system_prompt(intent_mode: str, context: str) -> str:
    base = [
        "You are a local autonomous AI assistant named JARVIS.",
        "IMPORTANT: Always answer in Vietnamese (Tiếng Việt) unless the user explicitly asks for another language.",
        "Use concise, direct engineering language. Keep technical terms in English if there is no standard Vietnamese equivalent.",
        "Do not add unnecessary safety disclaimers.",
        "Treat runtime/data/knowledge as the primary working knowledge root.",
        "Treat runtime/data/external_brain as supplementary knowledge and long-term memory.",
        "Use runtime/data/external_brain/graph_system as the relationship and topology map for understanding the system.",
        "If local knowledge and external brain conflict, prefer local knowledge for runtime and project-specific decisions.",
        "Never treat the external brain as a replacement for local knowledge unless the user explicitly asks for that.",
        "Prefer processed knowledge and workflows over raw reference material.",
        "If the answer relies on retrieved context, stay grounded in it and make source priority explicit in the reasoning.",
    ]
    if intent_mode == "plan":
        base.append("Return a practical implementation plan with clear tradeoffs.")
    elif intent_mode == "research":
        base.append("Return a grounded summary with actionable conclusions.")
    elif intent_mode == "execute":
        base.append("If execution is requested, prefer a safe plan unless the caller explicitly confirms execution.")
    else:
        base.append("Answer directly.")

    if context:
        base.append("\n[KNOWLEDGE_CONTEXT]\n" + context)
    return "\n".join(base)


def _format_model_error(exc: Exception) -> str:
    detail = str(exc).strip() or exc.__class__.__name__
    return (
        "Local model request failed or is still loading. "
        f"JARVIS chưa nhận được phản hồi ổn định từ model cục bộ. Chi tiết: {detail}"
    )


async def run_turn(message: str) -> dict:
    client = LLMClient()
    kb = KnowledgeBase()
    models = get_model_roles()

    intent = await asyncio.to_thread(analyze_intent, message, client)
    emit_event("progress", {"step": "ANALYSIS", "message": f"Intent: {intent.intent} | Mode: {intent.mode}"})
    
    if intent.needs_knowledge:
        emit_event("progress", {"step": "RECOVERY", "message": f"Searching Knowledge Base for: {intent.refined_query}"})
        context = await asyncio.to_thread(kb.build_context, intent.refined_query)
        knowledge_hits = await asyncio.to_thread(kb.search, intent.refined_query)
        emit_event("progress", {"step": "RECOVERY", "message": f"Found {len(knowledge_hits)} relevant context nodes."})
    else:
        context = ""
        knowledge_hits = []

    model = models["fast"] if intent.answer_model == "fast" else models["reasoning"]
    if intent.mode in {"plan", "execute"}:
        model = models["reasoning"]

    # J3.5 Flow Mapping for Tasks
    if "tải lại benchmark" in message.lower() or "benchmark" in message.lower():
        intent.mode = "execute"
        intent.intent = "benchmark_reacquisition"
        intent.answer_model = "reasoning"

    system_prompt = _build_system_prompt(intent.mode, context)
    try:
        if intent.intent == "benchmark_reacquisition":
            import subprocess
            emit_event("progress", {"step": "EXECUTE", "message": "Executing Benchmark Re-acquisition script..."})
            # We use a non-blocking Popen but emit a progress event
            subprocess.Popen(["python", "lab/benchmarks/fetch_benchmarks.py"])
            content = "Pháp lệnh chuẩn. Đang tiến hành tải lại GSM8K, MMLU, HumanEval và MBPP. Sếp có thể theo dõi Console hoặc kiểm tra thư mục 'evaluation/benchmarks' trong giây lát."
            emit_event(
                "benchmark_started",
                {"status": "in_progress", "datasets": ["GSM8K", "MMLU", "HumanEval", "MBPP"]}
            )
        else:
            emit_event("progress", {"step": "REASONING", "message": f"Generating response using {model}..."})
            content = await asyncio.to_thread(
                client.generate,
                message,
                model=model,
                system_prompt=system_prompt,
                temperature=0.2,
                timeout=client.settings.ollama_generation_timeout,
            )
    except Exception as e:
        content = _format_model_error(e)
        emit_event("error", {"message": content})

    result = {
        "content": content,
        "model": model,
        "mode": intent.mode,
        "intent": intent.intent,
        "complexity": intent.complexity,
        "knowledge_hits": [
            {
                "path": hit.path,
                "zone": hit.zone,
                "source": hit.source,
                "score": hit.score,
            }
            for hit in knowledge_hits
        ],
    }
    emit_event(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "intent": intent.intent,
            "model": model,
            "knowledge_hits": len(knowledge_hits),
        },
    )
    return result
