from __future__ import annotations

from typing import Any


HIGH_SIGNAL_KEYWORDS = {
    "agent",
    "agents",
    "reasoning",
    "memory",
    "eval",
    "evaluation",
    "benchmark",
    "attention",
    "transformer",
    "moe",
    "context",
    "retrieval",
    "rag",
    "tool",
    "protocol",
    "safety",
    "serving",
    "latency",
}
LOW_SIGNAL_KEYWORDS = {
    "webinar",
    "podcast",
    "community roundup",
    "event",
    "conference recap",
    "marketing",
    "sponsor",
    "partnership",
    "celebration",
}
HIGH_TRUST_TYPES = {"spec", "official_research", "docs", "official_blog"}


class SignalTriageAgent:
    def __init__(self, client, roles: dict[str, str], *, llm_review_budget: int = 6) -> None:
        self.client = client
        self.roles = roles
        self.llm_review_budget = llm_review_budget

    async def classify_batch(self, raw_signals: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        remaining_llm_reviews = self.llm_review_budget
        for signal in raw_signals:
            enriched = await self.summarize_signal(dict(signal))
            decision = await self.verify_signal(enriched, allow_llm_review=remaining_llm_reviews > 0)
            if decision["method"] == "llm":
                remaining_llm_reviews = max(0, remaining_llm_reviews - 1)
            enriched["verification"] = decision
            if decision["status"] == "VERIFIED" and int(decision["score"]) >= 3:
                accepted.append(enriched)
            else:
                rejected.append(enriched)
        return {"accepted": accepted, "rejected": rejected}

    async def summarize_signal(self, signal: dict[str, Any]) -> dict[str, Any]:
        signal["ai_summary"] = self._heuristic_summary(signal)
        return signal

    async def verify_signal(self, signal: dict[str, Any], *, allow_llm_review: bool = True) -> dict[str, Any]:
        heuristic = self._heuristic_decision(signal)
        if not self._needs_llm_review(signal, heuristic, allow_llm_review):
            return heuristic

        prompt = (
            f"Kiem chung tin hieu sau:\n"
            f"Tieu de: {signal.get('title', '')}\n"
            f"Tom tat: {signal.get('ai_summary', '')}\n"
            f"Nguon: {signal.get('source_type', '')}"
        )
        system_prompt = (
            "You are a critical AI researcher. Discard noise and keep only technically meaningful, relevant signals. "
            "Return JSON: {\"status\": \"VERIFIED|TRASH\", \"score\": 1-5, \"reason\": \"Vietnamese reasoning\"}."
        )
        try:
            if self.client is not None and self.client.server_available():
                decision_raw = await self.client.generate(
                    prompt,
                    model=self.roles["signal_triager"],
                    system_prompt=system_prompt,
                    json_format=True,
                    keep_alive=0,
                )
                decision = self.client.parse_json(decision_raw)
                decision["method"] = "llm"
                return self._normalize_decision(decision)
        except Exception:
            pass
        return heuristic

    def _heuristic_summary(self, signal: dict[str, Any]) -> str:
        title = str(signal.get("title") or "").strip()
        summary = str(signal.get("summary") or "").strip()
        source_type = str(signal.get("source_type") or "").strip() or "unknown"
        if summary:
            summary = summary[:320]
        return (
            f"- Nguon: {source_type}\n"
            f"- Tin hieu: {title or 'khong ro tieu de'}\n"
            f"- Noi dung chinh: {summary or 'chua co tom tat, can doc nguon goc'}"
        )

    def _heuristic_decision(self, signal: dict[str, Any]) -> dict[str, Any]:
        title = str(signal.get("title") or "").lower()
        body = f"{signal.get('summary', '')} {signal.get('ai_summary', '')}".lower()
        source_type = str(signal.get("source_type") or "").strip().lower()
        requires_triage = bool(signal.get("requires_triage"))
        score = 2

        if source_type in HIGH_TRUST_TYPES:
            score += 1
        if any(keyword in title or keyword in body for keyword in HIGH_SIGNAL_KEYWORDS):
            score += 1
        if any(keyword in title or keyword in body for keyword in LOW_SIGNAL_KEYWORDS):
            score -= 1
        if requires_triage and not any(keyword in title or keyword in body for keyword in HIGH_SIGNAL_KEYWORDS):
            score -= 1

        score = max(1, min(5, score))
        status = "VERIFIED" if score >= 3 else "TRASH"
        if status == "VERIFIED":
            reason = "Tin hieu co gia tri ky thuat duoc giu lai de dua vao queue nghien cuu."
        else:
            reason = "Tin hieu qua yeu, qua marketing, hoac chua du lien quan den agent/runtime."
        return {"status": status, "score": score, "reason": reason, "method": "heuristic"}

    def _normalize_decision(self, decision: dict[str, Any]) -> dict[str, Any]:
        status = str(decision.get("status") or "TRASH").upper()
        if status not in {"VERIFIED", "TRASH"}:
            status = "TRASH"
        try:
            score = int(decision.get("score") or 1)
        except (TypeError, ValueError):
            score = 1
        score = max(1, min(5, score))
        reason = str(decision.get("reason") or "").strip() or "Khong co ly do cu the."
        return {"status": status, "score": score, "reason": reason, "method": str(decision.get("method") or "llm")}

    def _needs_llm_review(self, signal: dict[str, Any], heuristic: dict[str, Any], allow_llm_review: bool) -> bool:
        if not allow_llm_review:
            return False
        score = int(heuristic["score"])
        if bool(signal.get("requires_triage")):
            return True
        if score in {2, 3}:
            return True
        title = str(signal.get("title") or "").lower()
        body = f"{signal.get('summary', '')} {signal.get('ai_summary', '')}".lower()
        if "agent" in title or "agent" in body or "protocol" in title or "eval" in body:
            return True
        return False
