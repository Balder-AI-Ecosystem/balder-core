from __future__ import annotations


BELIEF_OBSERVATION_RELIABILITY: dict[str, float] = {
    "route_surface": 0.85,
    "intent_control": 0.8,
    "reasoning_advisory": 0.4,
    "self_query": 0.6,
    "office_action": 0.9,
    "lab_runtime": 0.95,
    "lab_execution": 0.8,
    "grounding_contract": 0.7,
    "web_search": 0.8,
}


def belief_reliability(source: str, *, default: float = 0.5) -> float:
    return float(BELIEF_OBSERVATION_RELIABILITY.get(str(source or "").strip(), default))