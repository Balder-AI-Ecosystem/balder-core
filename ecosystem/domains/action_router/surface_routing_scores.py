"""Score-based surface diagnostics (JAVIS_ROUTING_ARCHITECTURE §7.2, §8.4).

Does not replace ``route_turn_surface`` ordering yet; attaches scores + runner-up for trace/self-repair.
"""

from __future__ import annotations

from typing import Any

from ecosystem.domains.desktop.desktop_route_contract import plan_desktop_route
from ecosystem.domains.office import matches_office_turn
from ecosystem.domains.web import NavigationMemory, matches_web_turn

from .entry_router import classify_entry_module
from .preflight_lite import build_preflight_lite
from .routing_adaptation import apply_history_bias_to_entry
from .routing_self_repair import lookup_router_surface_override
from .semantic_surface_router import score_surface_semantics
from .surface_mode_helpers import prefer_web_surface as _prefer_web_surface
from .surface_mode_helpers import normalize_mode_override as _normalize_mode_override

SURFACES = ("chat", "office", "web", "desktop", "lab")

# Bit positions for boolean routing signals. The mask is used as a compact
# signature for diagnostics, cache keys, and repeated-misroute analysis.
FEATURE_BITS: dict[str, int] = {
    "manual_chat_mode": 0,
    "router_override": 1,
    "desktop_pending_reply": 2,
    "office_matched": 3,
    "web_matched": 4,
    "prefer_web": 5,
    "desktop_matched": 6,
    "entry_lab": 7,
    "entry_office": 8,
    "entry_research": 9,
    "entry_desktop": 10,
    "pending_office_confirmation": 11,
    "pending_desktop_confirmation": 12,
}


def _empty_score_components() -> dict[str, dict[str, float]]:
    return {surface: {} for surface in SURFACES}


def _add_component(
    components: dict[str, dict[str, float]],
    scores: dict[str, float],
    *,
    surface: str,
    name: str,
    value: float,
) -> None:
    if not value:
        return
    components.setdefault(surface, {})[name] = float(value)
    scores[surface] = float(scores.get(surface, 0.0)) + float(value)


def _feature_mask(flags: dict[str, bool]) -> int:
    value = 0
    for name, bit in FEATURE_BITS.items():
        if bool(flags.get(name)):
            value |= 1 << bit
    return value


def compute_surface_routing_scores(
    message: str,
    *,
    settings,
    prior_turns: list[dict[str, Any]],
    navigation_memory: NavigationMemory,
    is_confirmation_only,
    desktop_pending_reply: bool = False,
    turn_note: dict[str, Any] | None = None,
    session_id: str | None = None,
    mode_override: str = "auto",
) -> dict[str, Any]:
    normalized_mode = _normalize_mode_override(mode_override)
    desktop_route = plan_desktop_route(message, settings=settings)
    desktop_plan = desktop_route.plan
    router_override = (
        lookup_router_surface_override(settings.state_dir, message) is not None
        if hasattr(settings, "state_dir")
        else False
    )
    web_matched = matches_web_turn(message, navigation_memory)
    office_matched = matches_office_turn(
        message, prior_turns=prior_turns, is_confirmation_only=is_confirmation_only
    )
    preflight = build_preflight_lite(
        message=message,
        prior_turns=prior_turns,
        turn_note=turn_note,
        desktop_pending_reply=desktop_pending_reply,
        is_confirmation_only=is_confirmation_only,
    )
    entry = classify_entry_module(
        message,
        preflight=preflight,
        office_matched=office_matched,
        web_matched=web_matched,
        desktop_plan_matched=bool(desktop_plan.matched),
    )
    entry = apply_history_bias_to_entry(entry, message, preflight, session_id=session_id)
    prefer_web = _prefer_web_surface(message, desktop_plan)

    feature_flags = {
        "manual_chat_mode": normalized_mode == "chat",
        "router_override": router_override,
        "desktop_pending_reply": desktop_pending_reply and not office_matched,
        "office_matched": office_matched,
        "web_matched": web_matched,
        "prefer_web": web_matched and prefer_web,
        "desktop_matched": bool(desktop_plan.matched),
        "entry_lab": entry.entry_module == "lab",
        "entry_office": entry.entry_module == "office",
        "entry_research": entry.entry_module == "research",
        "entry_desktop": entry.entry_module == "desktop",
        "pending_office_confirmation": bool(preflight.pending_office_confirmation),
        "pending_desktop_confirmation": bool(preflight.pending_desktop_confirm_reply),
    }
    scores: dict[str, float] = {surface: 0.0 for surface in SURFACES}
    components = _empty_score_components()
    semantic_bundle = score_surface_semantics(message)

    # RouteScore(surface) = sum(weight_i * signal_i) - penalties.
    _add_component(components, scores, surface="chat", name="base_chat", value=12.0)

    if feature_flags["manual_chat_mode"]:
        _add_component(components, scores, surface="chat", name="manual_chat_mode", value=100.0)
    if feature_flags["router_override"]:
        _add_component(components, scores, surface="chat", name="router_override", value=88.0)
    if feature_flags["desktop_pending_reply"]:
        _add_component(components, scores, surface="desktop", name="pending_desktop_reply", value=96.0)
    if feature_flags["office_matched"]:
        _add_component(components, scores, surface="office", name="office_match", value=100.0)
    if feature_flags["entry_office"]:
        _add_component(components, scores, surface="office", name="entry_bias", value=6.0)
    if feature_flags["entry_lab"]:
        _add_component(components, scores, surface="lab", name="entry_lab", value=90.0)
    if web_matched and prefer_web:
        _add_component(components, scores, surface="web", name="web_match_preferred", value=80.0)
    elif web_matched:
        _add_component(components, scores, surface="web", name="web_match", value=64.0)
    if feature_flags["entry_research"]:
        _add_component(components, scores, surface="web", name="entry_bias", value=6.0)
    if feature_flags["desktop_matched"]:
        _add_component(components, scores, surface="desktop", name="desktop_match", value=72.0)
    if feature_flags["entry_desktop"]:
        _add_component(components, scores, surface="desktop", name="entry_bias", value=8.0)
    if not office_matched and not web_matched and not feature_flags["desktop_matched"]:
        semantic_scores = dict(semantic_bundle.get("scores") or {})
        for surface in ("office", "web", "lab"):
            semantic_value = float(semantic_scores.get(surface, 0.0))
            if semantic_value >= 0.30:
                _add_component(
                    components,
                    scores,
                    surface=surface,
                    name="semantic_prototype",
                    value=round(semantic_value * 40.0, 3),
                )

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    top_surface, top_score = ranked[0]
    runner_up = ranked[1] if len(ranked) > 1 else ("", 0.0)
    feature_mask = _feature_mask(feature_flags)

    return {
        "scores": scores,
        "score_components": components,
        "top_surface": top_surface,
        "top_score": top_score,
        "runner_up_surface": runner_up[0],
        "runner_up_score": runner_up[1],
        "feature_flags": feature_flags,
        "feature_mask": feature_mask,
        "semantic_scores": semantic_bundle.get("scores", {}),
        "semantic_max_scores": semantic_bundle.get("max_scores", {}),
        "semantic_top_surface": semantic_bundle.get("top_surface", ""),
        "semantic_top_score": semantic_bundle.get("top_score", 0.0),
        "semantic_margin": semantic_bundle.get("margin", 0.0),
        "semantic_best_phrase": semantic_bundle.get("best_phrase", {}),
        "semantic_match_count": semantic_bundle.get("matched_phrase_count", {}),
        "signals": {
            "web_matched": web_matched,
            "office_matched": office_matched,
            "desktop_matched": bool(desktop_plan.matched),
            "prefer_web": prefer_web,
            "entry_module": entry.entry_module,
            "manual_chat_mode": normalized_mode == "chat",
        },
    }


def score_chosen_conflict(*, chosen_surface: str, score_bundle: dict[str, Any], min_margin: float = 8.0) -> bool:
    """True if another surface beats the chosen one by ``min_margin`` (diagnostics only)."""
    scores: dict[str, float] = dict(score_bundle.get("scores") or {})
    if not scores or chosen_surface not in scores:
        return False
    chosen = float(scores.get(chosen_surface, 0.0))
    for surface, value in scores.items():
        if surface == chosen_surface:
            continue
        if float(value) >= chosen + min_margin:
            return True
    return False
