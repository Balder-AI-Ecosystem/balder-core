from __future__ import annotations

from dataclasses import dataclass

from ..schemas.action_schema import BrowserAction


@dataclass
class PolicyContext:
    capability_id: str
    risk_class: str
    user_confirmed: bool


def allow_execution(action: BrowserAction, ctx: PolicyContext) -> bool:
    if action.risk_level == "high" and not ctx.user_confirmed:
        return False
    return True
