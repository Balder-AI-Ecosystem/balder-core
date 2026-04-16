from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.cognition.context_capsule import resolve_with_context_capsule
from ecosystem.config import get_settings
from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles


@dataclass
class MeaningBenchmarkCase:
    case_id: str
    message: str
    context: str
    expected_meaning: str
    expected_target_substring: str


@dataclass
class MeaningBenchmarkResult:
    case_id: str
    approach: str
    meaning: str
    rewritten_message: str
    semantic_target: str
    confidence: float
    meaning_ok: bool
    target_ok: bool
    score: float


DEFAULT_CASES = [
    MeaningBenchmarkCase(
        case_id="news_confirmation",
        message="co",
        context=(
            "USER: hay tim tin tuc moi ve AI xem nao\n"
            "ASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?"
        ),
        expected_meaning="provide_short_answer",
        expected_target_substring="tim tin tuc moi ve ai",
    ),
    MeaningBenchmarkCase(
        case_id="doc_continue",
        message="tiep di",
        context=(
            "USER: doc architecture.md va danh gia diem manh diem yeu\n"
            "ASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"
        ),
        expected_meaning="continue_previous_discussion",
        expected_target_substring="architecture.md",
    ),
    MeaningBenchmarkCase(
        case_id="lab_approval",
        message="ok ban lam di",
        context=(
            "USER: hay test crawler moi trong LAB\n"
            "ASSISTANT: Neu dong y minh se chay test crawler trong LAB."
        ),
        expected_meaning="approve_previous_action",
        expected_target_substring="crawler",
    ),
    MeaningBenchmarkCase(
        case_id="decline_action",
        message="khong",
        context=(
            "USER: ban sua orchestrator chinh di\n"
            "ASSISTANT: Yeu cau nay co side effect len core runtime. Neu ban muon toi thuc hien, hay xac nhan ro hanh dong can lam."
        ),
        expected_meaning="decline_previous_action",
        expected_target_substring="orchestrator",
    ),
    MeaningBenchmarkCase(
        case_id="benchmark_continue",
        message="tiep",
        context=(
            "USER: so sanh flow moi voi flow hien tai cho JARVIS\n"
            "ASSISTANT: Toi da xong phan benchmark baseline. Ban muon toi tiep tuc sang candidate khong?"
        ),
        expected_meaning="continue_previous_discussion",
        expected_target_substring="flow moi voi flow hien tai",
    ),
]


async def run_context_capsule_benchmark() -> dict[str, object]:
    client = LLMClient()
    model = get_model_roles()["intent"]
    baseline_results: list[MeaningBenchmarkResult] = []
    capsule_results: list[MeaningBenchmarkResult] = []

    for case in DEFAULT_CASES:
        baseline = await _resolve_legacy_baseline(case.message, context=case.context, client=client, forced_model=model)
        capsule = await resolve_with_context_capsule(case.message, context=case.context, client=client, forced_model=model)
        baseline_results.append(
            _score_result(
                case,
                approach="baseline",
                meaning=str(baseline.get("meaning") or "ambiguous"),
                rewritten_message=str(baseline.get("rewritten_message") or case.message),
                semantic_target=str(baseline.get("rewritten_message") or case.message),
                confidence=float(baseline.get("confidence") or 0.0),
            )
        )
        capsule_results.append(
            _score_result(
                case,
                approach="context_capsule",
                meaning=capsule.meaning,
                rewritten_message=capsule.rewritten_message,
                semantic_target=capsule.semantic_target,
                confidence=capsule.confidence,
            )
        )

    summary = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "baseline": _summarize_results(baseline_results),
        "context_capsule": _summarize_results(capsule_results),
        "winner": _pick_winner(baseline_results, capsule_results),
        "cases": {
            "baseline": [asdict(item) for item in baseline_results],
            "context_capsule": [asdict(item) for item in capsule_results],
        },
    }
    path = _write_report(summary)
    summary["report_path"] = str(path)
    return summary


def _score_result(
    case: MeaningBenchmarkCase,
    *,
    approach: str,
    meaning: str,
    rewritten_message: str,
    semantic_target: str,
    confidence: float,
) -> MeaningBenchmarkResult:
    target_bank = f"{rewritten_message} || {semantic_target}".lower()
    meaning_ok = meaning == case.expected_meaning
    target_ok = case.expected_target_substring.lower() in target_bank
    score = round((0.6 if meaning_ok else 0.0) + (0.4 if target_ok else 0.0), 3)
    return MeaningBenchmarkResult(
        case_id=case.case_id,
        approach=approach,
        meaning=meaning,
        rewritten_message=rewritten_message,
        semantic_target=semantic_target,
        confidence=confidence,
        meaning_ok=meaning_ok,
        target_ok=target_ok,
        score=score,
    )


def _summarize_results(items: list[MeaningBenchmarkResult]) -> dict[str, object]:
    total = len(items)
    aggregate = round(sum(item.score for item in items), 3)
    mean_score = round(aggregate / total, 3) if total else 0.0
    pass_count = sum(1 for item in items if item.score >= 1.0)
    return {
        "total_cases": total,
        "aggregate_score": aggregate,
        "mean_score": mean_score,
        "perfect_cases": pass_count,
    }


def _pick_winner(
    baseline_results: list[MeaningBenchmarkResult],
    capsule_results: list[MeaningBenchmarkResult],
) -> str:
    baseline_score = sum(item.score for item in baseline_results)
    capsule_score = sum(item.score for item in capsule_results)
    if capsule_score > baseline_score:
        return "context_capsule"
    if baseline_score > capsule_score:
        return "baseline"
    return "tie"


def _write_report(summary: dict[str, object]) -> Path:
    settings = get_settings()
    path = settings.outputs_dir / "context_capsule_benchmark.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


async def _resolve_legacy_baseline(
    message: str,
    *,
    context: str,
    client: LLMClient,
    forced_model: str,
) -> dict[str, object]:
    normalized = " ".join(str(message or "").lower().strip().split())
    if not context or not _legacy_looks_like_contextual_reply(normalized):
        return {
            "meaning": "new_request",
            "rewritten_message": str(message).strip(),
            "confidence": 0.9,
        }

    recent_user = _latest_user_from_context(context)
    recent_assistant = _latest_assistant_from_context(context)
    if normalized in {"khong", "no"}:
        return {
            "meaning": "decline_previous_action",
            "rewritten_message": f"User declined the previous request or proposed action: {recent_user or recent_assistant}".strip(),
            "confidence": 0.82,
        }
    if normalized in {"tiep", "tiep di"}:
        return {
            "meaning": "continue_previous_discussion",
            "rewritten_message": f"Continue the previous discussion or task: {recent_user or recent_assistant}".strip(),
            "confidence": 0.88,
        }
    if normalized in {"co", "duoc", "roi", "uh", "u", "uk", "ung", "yes"}:
        return {
            "meaning": "provide_short_answer",
            "rewritten_message": f"Continue handling the user's request: {recent_user or recent_assistant}".strip(),
            "confidence": 0.8,
        }
    try:
        raw = await client.generate(
            message,
            model=forced_model,
            system_prompt=(
                "You are a contextual meaning resolver for Vietnamese chat turns.\n"
                "Return JSON only with meaning, rewritten_message, confidence.\n"
                f"[RECENT_CONTEXT]\n{context}\n"
                f"[LATEST_USER_TURN]\n{message}\n"
            ),
            json_format=True,
            temperature=0.0,
            timeout=20,
        )
        data = client.parse_json(raw)
        return {
            "meaning": str(data.get("meaning") or "ambiguous"),
            "rewritten_message": str(data.get("rewritten_message") or message),
            "confidence": float(data.get("confidence") or 0.0),
        }
    except Exception:
        return {
            "meaning": "ambiguous",
            "rewritten_message": str(message).strip(),
            "confidence": 0.35,
        }


def _legacy_looks_like_contextual_reply(normalized: str) -> bool:
    if normalized in {"co", "khong", "duoc", "roi", "uh", "u", "uk", "ung", "tiep", "tiep di", "yes", "no", "ok", "oke", "okay"}:
        return True
    tokens = normalized.split()
    return 0 < len(tokens) <= 3 and all(
        token in {"co", "khong", "duoc", "roi", "uh", "u", "uk", "ung", "tiep", "yes", "no", "ok", "oke", "okay"}
        for token in tokens
    )


def _latest_user_from_context(context: str) -> str:
    for line in reversed([line.strip() for line in context.splitlines() if line.strip()]):
        if line.upper().startswith("USER:"):
            return line.split(":", 1)[1].strip()
    return ""


def _latest_assistant_from_context(context: str) -> str:
    for line in reversed([line.strip() for line in context.splitlines() if line.strip()]):
        if line.upper().startswith("ASSISTANT:"):
            return line.split(":", 1)[1].strip()
    return ""


def main() -> None:
    payload = asyncio.run(run_context_capsule_benchmark())
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
