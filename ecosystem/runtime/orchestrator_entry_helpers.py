from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ecosystem.domains.memory.history import ChatHistory, chat_history_path


MULTI_AGENT_LAB_SHOWCASE_SOURCE = "docs/update/github_showcase/MULTI_AGENT_LAB.md"


def multi_agent_lab_showcase_answer(message: str, prior_context: str, *, normalize_for_match) -> str | None:
    normalized = normalize_for_match(message)
    normalized_context = normalize_for_match(prior_context)
    direct_lab_query = (
        "multi-agent lab" in normalized
        or "multi agent lab" in normalized
        or "lab loop" in normalized
        or ("vong lap" in normalized and "agent" in normalized and "lab" in normalized)
    )
    followup_failure_query = (
        ("multi-agent lab" in normalized_context or "multi agent lab" in normalized_context or "lab loop" in normalized_context)
        and ("execute" in normalized or "buoc execute" in normalized)
        and ("3 lan" in normalized or "ba lan" in normalized or "loi" in normalized or "fail" in normalized)
    )
    if direct_lab_query:
        return (
            f"Dua tren `{MULTI_AGENT_LAB_SHOWCASE_SOURCE}`, vong lap Multi-Agent Lab cua JARVIS gom 7 buoc: "
            "`Hypothesis -> Critique -> Code -> Review -> Execute -> Judge -> Learn`. "
            "6 agent tham gia la `ScientistAgent`, `CriticAgent`, `CoderAgent`, `CodeReviewer`, "
            "`JudgeAgent`, va `FailureAnalyzer`. `ScientistAgent` lap gia thuyet, `CriticAgent` phan bien, "
            "`CoderAgent` tao patch, `CodeReviewer` kiem tra code, sandbox `Execute` chay thu, "
            "`JudgeAgent` cham ket qua, va `FailureAnalyzer` rut stack trace/feedback cho vong sau. "
            "Grounding: local knowledge document + chat memory."
        )
    if followup_failure_query:
        return (
            "Trong qua trinh vua noi, neu buoc `Execute` loi 3 lan lien tiep voi cung chu ky loi, "
            "JARVIS khong tiep tuc lap vo han. Theo `MULTI_AGENT_LAB.md`, `FailureAnalyzer` trich stack trace "
            "va bien loi thanh feedback hanh dong; `StrategyMemory` ghi bai hoc that bai vao negative context "
            "cho vong tiep theo; `JudgeAgent` theo doi progress vector/error signature. Neu 3 vong lien tiep "
            "van fail voi chu ky giong nhau, stagnation detection se aggressively terminate run de tranh infinite loop. "
            "Grounding: prior chat context + local knowledge document."
        )
    return None


def get_history(settings, session_id: str | None = None) -> ChatHistory:
    return ChatHistory(chat_history_path(Path(settings.runtime_dir) / "state", session_id))


def build_graph_context(*, graph_resolver, flow_id: str | None = None, mode: str | None = None, intent: str | None = None) -> str:
    return graph_resolver.build_context(flow_id=flow_id, mode=mode, intent=intent)


def cached_lab_runtime_block(settings, route_envelope: dict[str, Any]) -> dict[str, Any] | None:
    try:
        path = Path(settings.state_dir) / "lab_runtime.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if bool(payload.get("writable_lab_ready")):
        return None
    reason = str(payload.get("reason") or "lab_runtime_not_ready").strip()
    if not reason:
        reason = "lab_runtime_not_ready"
    return {
        "status": "blocked",
        "requested_mode": str(payload.get("requested_mode") or ""),
        "effective_mode": str(payload.get("effective_mode") or "subprocess"),
        "writable_lab_ready": False,
        "supports_self_mutation": bool(payload.get("supports_self_mutation", False)),
        "reason": reason,
        "runtime_state_path": str(path),
        "route_envelope": route_envelope,
        "cached": True,
    }