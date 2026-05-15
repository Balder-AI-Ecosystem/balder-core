from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

SEMANTIC_SURFACE_PROTOTYPES: dict[str, tuple[str, ...]] = {
    "office": (
        "gui email gmail inbox thu moi hop thu",
        "lich hop calendar meeting dat lich moi",
        "drive tai lieu report bao cao docs sheets spreadsheet",
        "tao file tong hop bien ban tai lieu tren drive",
    ),
    "web": (
        "tim tren mang tra cuu thong tin bai viet",
        "mo website vao trang web click doc noi dung",
        "facebook group youtube google search ket qua moi nhat",
        "vao web tim thong tin va doc bai dang",
    ),
    "lab": (
        "lab multi agent loop hypothesis critique execute judge learn",
        "knowledge retrieval logic gap benchmark trace graph topology",
        "self upgrade pipeline runtime inspection code review fix",
    ),
}


def _normalize_text(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or "").lower())
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _token_counts(value: str) -> Counter[str]:
    normalized = _normalize_text(value)
    return Counter(token for token in normalized.split() if token)


def _cosine_similarity(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    keys = set(a) | set(b)
    dot = sum(float(a.get(key, 0)) * float(b.get(key, 0)) for key in keys)
    norm_a = math.sqrt(sum(float(value) * float(value) for value in a.values()))
    norm_b = math.sqrt(sum(float(value) * float(value) for value in b.values()))
    if not norm_a or not norm_b:
        return 0.0
    return dot / (norm_a * norm_b)


def score_surface_semantics(
    message: str,
    *,
    prototypes: dict[str, tuple[str, ...]] | None = None,
) -> dict[str, object]:
    banks = prototypes or SEMANTIC_SURFACE_PROTOTYPES
    message_vector = _token_counts(message)
    scores: dict[str, float] = {}
    max_scores: dict[str, float] = {}
    best_phrase: dict[str, str] = {}
    matched_phrase_count: dict[str, int] = {}

    for surface, phrases in banks.items():
        best_score = 0.0
        winner = ""
        phrase_scores: list[float] = []
        for phrase in phrases:
            score = _cosine_similarity(message_vector, _token_counts(phrase))
            phrase_scores.append(score)
            if score > best_score:
                best_score = score
                winner = phrase
        ranked_phrase_scores = sorted(phrase_scores, reverse=True)
        aggregate = float(ranked_phrase_scores[0]) if ranked_phrase_scores else 0.0
        if len(ranked_phrase_scores) > 1:
            aggregate += float(ranked_phrase_scores[1]) * 0.35
        aggregate = min(1.0, aggregate)
        scores[surface] = round(aggregate, 6)
        max_scores[surface] = round(best_score, 6)
        best_phrase[surface] = winner
        matched_phrase_count[surface] = sum(1 for score in phrase_scores if score >= 0.2)

    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_surface, top_score = ranked[0] if ranked else ("chat", 0.0)
    runner_up_surface, runner_up_score = ranked[1] if len(ranked) > 1 else ("", 0.0)
    return {
        "scores": scores,
        "max_scores": max_scores,
        "best_phrase": best_phrase,
        "matched_phrase_count": matched_phrase_count,
        "top_surface": top_surface,
        "top_score": top_score,
        "runner_up_surface": runner_up_surface,
        "runner_up_score": runner_up_score,
        "margin": round(float(top_score) - float(runner_up_score), 6),
    }
