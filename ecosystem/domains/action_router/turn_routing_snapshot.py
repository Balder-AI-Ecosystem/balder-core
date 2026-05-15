from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from .preflight_lite import PreflightLite
from .routing_taxonomy import (
    AMBIGUOUS_CLEAR,
    AMBIGUOUS_NEEDS_CONFIRMATION,
    ACTION_MODE_UNKNOWN,
    AUTO_ACTION_MIN_ENTRY_CONFIDENCE,
    ROUTING_OUTCOME_CONFLICT_MATCH,
    ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE,
    ROUTING_OUTCOME_OK,
    ROUTING_OUTCOME_WEAK_MATCH,
)
from .surfaces import TurnSurfaceDecision


@dataclass
class TurnRoutingSnapshot:
    """Central routing diagnostics (JAVIS_ROUTING_ARCHITECTURE §7.1, §8)."""

    decision_id: str = field(default_factory=lambda: uuid4().hex[:12])
    surface: str = ""
    turn_kind: str = ""
    routing_source: str = ""
    entry_module: str = ""
    entry_confidence: float = 0.0
    entry_fallback: bool = False
    web_navigation_attempted: bool = False
    web_navigation_status: str = "not_applicable"
    web_navigation_miss_reason: str | None = None
    office_handler_attempted: bool = False
    office_handler_status: str = "not_applicable"
    office_handler_miss_reason: str | None = None
    ambiguous_state: str | None = None
    router_ambiguous_state: str = AMBIGUOUS_CLEAR
    routing_outcome_code: str = ROUTING_OUTCOME_OK
    primary_action_mode: str = ACTION_MODE_UNKNOWN
    secondary_surfaces: list[str] = field(default_factory=list)
    surface_scores: dict[str, float] = field(default_factory=dict)
    score_components: dict[str, dict[str, float]] = field(default_factory=dict)
    feature_flags: dict[str, bool] = field(default_factory=dict)
    feature_mask: int = 0
    score_top_surface: str = ""
    score_runner_up_surface: str = ""
    score_runner_up_score: float = 0.0
    score_conflict: bool = False
    secondary_surface_observed: str | None = None
    secondary_surface_status: str | None = None
    secondary_surface_used: str | None = None
    capability_snapshot: dict[str, Any] = field(default_factory=dict)
    balder_route_plan: dict[str, Any] = field(default_factory=dict)
    routing_cost_tier: str = "standard"
    router_phases: str = "understand_plan_execute_inline"

    @classmethod
    def from_surface(cls, decision: TurnSurfaceDecision) -> TurnRoutingSnapshot:
        meta = decision.to_metadata()
        snap = cls(
            surface=str(meta.get("action_surface") or ""),
            turn_kind=str(meta.get("turn_kind") or ""),
            routing_source=str(meta.get("routing_source") or ""),
            entry_module=str(meta.get("entry_module") or ""),
            entry_confidence=float(meta.get("entry_confidence") or 0.0),
            entry_fallback=bool(meta.get("entry_fallback")),
        )
        balder_plan = dict(meta.get("balder_route_plan") or {})
        snap.balder_route_plan = balder_plan
        if balder_plan:
            snap.router_phases = str(
                balder_plan.get("router_phases") or "intent_capability_endpoint_auto_serializer"
            )
        snap.apply_entry_confidence_policy()
        return snap

    def infer_action_mode(self, message: str) -> None:
        from .routing_heuristics import infer_primary_action_mode

        self.primary_action_mode = infer_primary_action_mode(message)

    def apply_preflight_ambiguous(self, preflight: PreflightLite) -> None:
        if preflight.pending_office_confirmation or preflight.pending_desktop_confirm_reply:
            self.router_ambiguous_state = AMBIGUOUS_NEEDS_CONFIRMATION
        elif self.router_ambiguous_state == AMBIGUOUS_NEEDS_CONFIRMATION:
            self.router_ambiguous_state = AMBIGUOUS_CLEAR

    def apply_entry_confidence_policy(self) -> None:
        if (
            self.entry_fallback
            and self.entry_confidence > 0
            and self.entry_confidence < AUTO_ACTION_MIN_ENTRY_CONFIDENCE
            and self.routing_outcome_code == ROUTING_OUTCOME_OK
        ):
            self.routing_outcome_code = ROUTING_OUTCOME_WEAK_MATCH

    def apply_score_bundle(self, *, chosen_surface: str, bundle: dict[str, Any]) -> None:
        from .surface_routing_scores import score_chosen_conflict

        scores = dict(bundle.get("scores") or {})
        score_components = {
            str(surface): dict(components or {})
            for surface, components in dict(bundle.get("score_components") or {}).items()
        }
        self.surface_scores = scores
        self.score_components = score_components
        self.feature_flags = {
            str(name): bool(value)
            for name, value in dict(bundle.get("feature_flags") or {}).items()
        }
        self.feature_mask = int(bundle.get("feature_mask") or 0)
        self.score_top_surface = str(bundle.get("top_surface") or "")
        self.score_runner_up_surface = str(bundle.get("runner_up_surface") or "")
        self.score_runner_up_score = float(bundle.get("runner_up_score") or 0.0)
        self.score_conflict = score_chosen_conflict(chosen_surface=chosen_surface, score_bundle=bundle)
        chosen_val = float(scores.get(chosen_surface, 0.0))
        secondary: list[str] = []
        for name, val in scores.items():
            if name == chosen_surface:
                continue
            if val > 0 and val >= chosen_val - 12.0:
                secondary.append(name)
        self.secondary_surfaces = sorted(secondary, key=lambda x: scores.get(x, 0.0), reverse=True)[:5]
        if self.score_conflict and self.routing_outcome_code in (
            ROUTING_OUTCOME_OK,
            ROUTING_OUTCOME_WEAK_MATCH,
        ):
            self.routing_outcome_code = ROUTING_OUTCOME_CONFLICT_MATCH

    def apply_cost_tier(self, *, message: str, intent_complexity: str | None) -> None:
        from .routing_heuristics import infer_routing_cost_tier

        self.routing_cost_tier = infer_routing_cost_tier(
            message=message, intent_complexity=intent_complexity
        )

    def mark_web_navigation_missed(self, reason: str = "navigation_handler_returned_none") -> None:
        self.web_navigation_attempted = True
        self.web_navigation_status = "missed"
        self.web_navigation_miss_reason = reason
        self.routing_outcome_code = ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE
        if self.ambiguous_state is None:
            self.ambiguous_state = "matched_but_unexecutable"

    def mark_web_navigation_handled(self) -> None:
        self.web_navigation_attempted = True
        self.web_navigation_status = "handled"
        self.web_navigation_miss_reason = None
        if self.routing_outcome_code == ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE:
            self.routing_outcome_code = ROUTING_OUTCOME_OK
        self.ambiguous_state = None

    def mark_office_handler_missed(self, reason: str = "office_handler_returned_none") -> None:
        self.office_handler_attempted = True
        self.office_handler_status = "missed"
        self.office_handler_miss_reason = reason
        if self.routing_outcome_code == ROUTING_OUTCOME_OK:
            self.routing_outcome_code = ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE
        if self.ambiguous_state is None:
            self.ambiguous_state = "matched_but_unexecutable"

    def mark_office_handler_handled(self) -> None:
        self.office_handler_attempted = True
        self.office_handler_status = "handled"
        self.office_handler_miss_reason = None
        if self.routing_outcome_code == ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE:
            self.routing_outcome_code = ROUTING_OUTCOME_OK
        self.ambiguous_state = None

    def mark_surface_fallback_attempted(self, surface: str, *, status: str = "attempted") -> None:
        self.secondary_surface_observed = str(surface or "").strip() or None
        self.secondary_surface_status = status

    def mark_surface_fallback_handled(self, surface: str) -> None:
        self.secondary_surface_observed = str(surface or "").strip() or None
        self.secondary_surface_status = "handled"
        self.secondary_surface_used = str(surface or "").strip() or None
        self.routing_outcome_code = ROUTING_OUTCOME_OK
        self.ambiguous_state = None

    def to_result_dict(self) -> dict[str, Any]:
        result = {
            "decision_id": self.decision_id,
            "surface": self.surface,
            "turn_kind": self.turn_kind,
            "routing_source": self.routing_source,
            "entry_module": self.entry_module,
            "entry_confidence": self.entry_confidence,
            "entry_fallback": self.entry_fallback,
            "web_navigation_attempted": self.web_navigation_attempted,
            "web_navigation_status": self.web_navigation_status,
            "web_navigation_miss_reason": self.web_navigation_miss_reason,
            "office_handler_attempted": self.office_handler_attempted,
            "office_handler_status": self.office_handler_status,
            "office_handler_miss_reason": self.office_handler_miss_reason,
            "ambiguous_state": self.ambiguous_state,
            "router_ambiguous_state": self.router_ambiguous_state,
            "routing_outcome_code": self.routing_outcome_code,
            "primary_action_mode": self.primary_action_mode,
            "secondary_surfaces": list(self.secondary_surfaces),
            "surface_scores": dict(self.surface_scores),
            "score_components": {k: dict(v) for k, v in self.score_components.items()},
            "feature_flags": dict(self.feature_flags),
            "feature_mask": self.feature_mask,
            "score_top_surface": self.score_top_surface,
            "score_runner_up_surface": self.score_runner_up_surface,
            "score_runner_up_score": self.score_runner_up_score,
            "score_conflict": self.score_conflict,
            "secondary_surface_observed": self.secondary_surface_observed,
            "secondary_surface_status": self.secondary_surface_status,
            "secondary_surface_used": self.secondary_surface_used,
            "capability_snapshot": dict(self.capability_snapshot),
            "balder_route_plan": dict(self.balder_route_plan),
            "routing_cost_tier": self.routing_cost_tier,
            "router_phases": self.router_phases,
        }
        return result

    def to_metadata(self) -> dict[str, Any]:
        return {"turn_routing": self.to_result_dict()}
