"""Async deep-reasoning advisory call used during escalation (G2 split from orchestrator)."""

from __future__ import annotations

import time
from typing import Any

from ecosystem.intelligence.llm_serving import LLMClient


async def _run_deep_reasoning(
    *,
    client: LLMClient,
    models: dict[str, str],
    escalation: dict[str, Any],
    context_bundle: str,
) -> dict[str, Any]:
    if not escalation.get("should_escalate"):
        return {"used": False, "latency_ms": 0, "error": None, "advisory": None}

    target_role = str(escalation.get("target_role") or "planner_reasoner")
    model = models.get(target_role) or models.get("reasoning")
    prompt = (
        "Return JSON only using this schema:\n"
        "{\n"
        '  "summary": "short advisory summary",\n'
        '  "findings": ["specific finding"],\n'
        '  "recommended_next_step": "safe next step",\n'
        '  "answer_style": "direct|careful|ask_clarifying"\n'
        "}\n\n"
        "This is advisory-only. Do not execute actions, do not change control_mode, "
        "and do not convert chat into execution.\n\n"
        f"Escalation reason: {escalation.get('reason')}\n"
        f"Priority: {escalation.get('priority')}\n\n"
        "[CONTEXT_BUNDLE]\n"
        f"{context_bundle}"
    )
    started = time.perf_counter()
    try:
        raw = await client.generate(
            prompt,
            model=model,
            system_prompt=(
                "You are a deep reasoning advisor for JARVIS. "
                "Return compact JSON only. Preserve deterministic safety gates."
            ),
            temperature=0.0,
            json_format=True,
            timeout=min(client.settings.ollama_generation_timeout, 90),
        )
        model = str(getattr(client, "last_model_used", "") or model)
        parsed = client.parse_json(raw)
        advisory = {
            "summary": str(parsed.get("summary") or "").strip(),
            "findings": [
                str(item).strip()
                for item in (parsed.get("findings") or [])
                if str(item).strip()
            ][:6],
            "recommended_next_step": str(parsed.get("recommended_next_step") or "").strip(),
            "answer_style": str(parsed.get("answer_style") or "direct").strip() or "direct",
        }
        if not advisory["summary"] and not advisory["findings"]:
            return {
                "used": False,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "error": "empty_advisory",
                "advisory": None,
                "model": model,
            }
        return {
            "used": True,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": None,
            "advisory": advisory,
            "model": model,
        }
    except Exception as exc:
        return {
            "used": False,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "error": str(exc).strip() or exc.__class__.__name__,
            "advisory": None,
            "model": model,
        }
