from __future__ import annotations

from typing import Literal

from ..schemas.action_schema import BrowserAction

RiskClass = Literal["read_only", "local_write", "external_side_effect", "external_write"]


def classify_browser_risk(action: BrowserAction) -> RiskClass:
    if action.intent in {"observe", "navigate"} and action.risk_level == "low":
        return "read_only"
    if action.intent in {"type", "select"}:
        return "local_write"
    if action.intent in {"click", "download"} and action.risk_level == "high":
        return "external_write"
    return "external_side_effect"
