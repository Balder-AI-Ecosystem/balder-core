from __future__ import annotations

import json
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ecosystem.config.settings import CONFIG_DIR


SELF_KEYWORDS = (
    "jarvis",
    "external brain",
    "self model",
    "runtime",
    "repo",
    "repository",
    "codebase",
    "module",
    "service",
    "route",
    "endpoint",
    "api",
    "orchestrator",
    "watchdog",
    "preflight",
    "scheduler",
    "graph",
    "dependency",
    "architecture",
    "trace",
    "log",
    "config",
    "file",
    "folder",
    "thu muc",
    "tap tin",
    "ma nguon",
    "kien truc",
    "he thong",
    "phu thuoc",
    "dich vu",
    "module nao",
)

PROCEDURAL_KEYWORDS = (
    "how to",
    "how do",
    "lam sao",
    "cach",
    "huong dan",
    "workflow",
    "playbook",
    "checklist",
    "template",
    "prompt pattern",
    "runbook",
    "steps",
    "trien khai",
    "thuc hien",
    "implement",
    "setup",
)

USER_KEYWORDS = (
    "preference",
    "preferences",
    "so thich",
    "uu tien",
    "goal",
    "goals",
    "muc tieu",
    "long term",
    "dai han",
    "remember that",
    "nho rang",
    "ke hoach cua toi",
    "du an cua toi",
    "project cua toi",
    "thoi quen cua toi",
)


def _normalize_for_match(text: str) -> str:
    lowered = text.lower().strip()
    folded = unicodedata.normalize("NFKD", lowered)
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _contains_any(text: str, keywords: tuple[str, ...]) -> bool:
    return any(keyword in text for keyword in keywords)


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


@dataclass(frozen=True)
class ComputeBudgetProfile:
    profile_id: str
    serving_mode: str
    reasoning_tier: str
    max_context_budget: int
    rerank_budget: int
    retrieval_depth_budget: int
    allowed_operations: tuple[str, ...]
    fallback_order: tuple[str, ...]

    def allows(self, operation: str) -> bool:
        return operation in self.allowed_operations


@dataclass(frozen=True)
class KnowledgeRoute:
    query: str
    primary_lane: str
    lane_order: tuple[str, ...]
    local_priority: bool
    reason: str
    budget: ComputeBudgetProfile

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "primary_lane": self.primary_lane,
            "lane_order": list(self.lane_order),
            "local_priority": self.local_priority,
            "reason": self.reason,
            "budget": asdict(self.budget),
        }


class RetrievalPolicy:
    def __init__(self, config_path: Path | None = None) -> None:
        path = config_path or (CONFIG_DIR / "compute_profiles.json")
        config = _read_json(path, default={})
        profiles_cfg = config.get("profiles", {}) if isinstance(config.get("profiles"), dict) else {}
        self.default_profile_id = str(config.get("default_profile_id") or "balanced_local")
        self.profiles = {
            profile_id: self._build_profile(profile_id, data)
            for profile_id, data in profiles_cfg.items()
            if isinstance(data, dict)
        }
        if self.default_profile_id not in self.profiles:
            self.profiles[self.default_profile_id] = self._build_profile(
                self.default_profile_id,
                {
                    "serving_mode": "local",
                    "reasoning_tier": "balanced",
                    "max_context_budget": 4,
                    "rerank_budget": 8,
                    "retrieval_depth_budget": 4,
                    "allowed_operations": [
                        "keyword",
                        "lane_routing",
                        "provenance_rerank",
                        "freshness_rerank",
                    ],
                    "fallback_order": ["degraded_local"],
                },
            )

    def resolve(self, profile_id: str | None = None, *, top_k: int | None = None) -> ComputeBudgetProfile:
        selected = self.profiles.get(profile_id or self.default_profile_id)
        if selected is None:
            selected = self.profiles[self.default_profile_id]

        if top_k is None or top_k <= 0:
            return selected

        return ComputeBudgetProfile(
            profile_id=selected.profile_id,
            serving_mode=selected.serving_mode,
            reasoning_tier=selected.reasoning_tier,
            max_context_budget=max(1, top_k),
            rerank_budget=max(selected.rerank_budget, top_k * 2),
            retrieval_depth_budget=max(selected.retrieval_depth_budget, top_k),
            allowed_operations=selected.allowed_operations,
            fallback_order=selected.fallback_order,
        )

    def _build_profile(self, profile_id: str, data: dict[str, Any]) -> ComputeBudgetProfile:
        return ComputeBudgetProfile(
            profile_id=profile_id,
            serving_mode=str(data.get("serving_mode") or "local"),
            reasoning_tier=str(data.get("reasoning_tier") or "balanced"),
            max_context_budget=max(1, int(data.get("max_context_budget") or 4)),
            rerank_budget=max(1, int(data.get("rerank_budget") or 8)),
            retrieval_depth_budget=max(1, int(data.get("retrieval_depth_budget") or 4)),
            allowed_operations=tuple(str(item) for item in (data.get("allowed_operations") or [])),
            fallback_order=tuple(str(item) for item in (data.get("fallback_order") or [])),
        )


class KnowledgeRouter:
    def __init__(self, config_path: Path | None = None, policy: RetrievalPolicy | None = None) -> None:
        path = config_path or (CONFIG_DIR / "external_brain_v2.json")
        self.config = _read_json(path, default={})
        self.policy = policy or RetrievalPolicy()
        lane_order = self.config.get("lane_order", {})
        self.lane_order = {
            lane: tuple(str(item) for item in values)
            for lane, values in lane_order.items()
            if isinstance(values, list)
        }

    def route(
        self,
        query: str,
        *,
        profile_id: str | None = None,
        top_k: int | None = None,
    ) -> KnowledgeRoute:
        normalized = _normalize_for_match(query)
        primary_lane, reason = self._classify_lane(normalized)
        budget = self.policy.resolve(profile_id, top_k=top_k)
        lane_order = self.lane_order.get(primary_lane, (primary_lane,))
        if not budget.allows("cross_lane_expansion"):
            lane_order = lane_order[:2]
        return KnowledgeRoute(
            query=query,
            primary_lane=primary_lane,
            lane_order=lane_order,
            local_priority=primary_lane in {"self", "procedural", "user"},
            reason=reason,
            budget=budget,
        )

    def _classify_lane(self, normalized_query: str) -> tuple[str, str]:
        has_self = _contains_any(normalized_query, SELF_KEYWORDS)
        has_procedural = _contains_any(normalized_query, PROCEDURAL_KEYWORDS)
        has_user = _contains_any(normalized_query, USER_KEYWORDS)

        if has_user:
            return "user", "matched long-term user memory hints"
        if has_self and has_procedural:
            return "procedural", "matched system-internal how-to hints"
        if has_self:
            return "self", "matched runtime or repo topology hints"
        if has_procedural:
            return "procedural", "matched workflow or how-to hints"
        return "world", "defaulted to world knowledge"
