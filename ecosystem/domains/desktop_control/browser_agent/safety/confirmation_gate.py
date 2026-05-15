from __future__ import annotations

from dataclasses import dataclass

from ..schemas.action_schema import BrowserAction


@dataclass
class ConfirmationRequirement:
    required: bool
    reason: str


def requires_confirmation(action: BrowserAction) -> ConfirmationRequirement:
    if action.intent in {"click", "type", "select"} and action.risk_level == "high":
        return ConfirmationRequirement(True, "high_risk_user_input")
    if action.intent == "download":
        return ConfirmationRequirement(True, "download")
    return ConfirmationRequirement(False, "low_risk")
