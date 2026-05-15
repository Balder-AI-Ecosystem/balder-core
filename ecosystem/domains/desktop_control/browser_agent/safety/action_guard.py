from __future__ import annotations

from ..schemas.action_schema import BrowserAction
from .actionability import ActionabilityReport
from .confirmation_gate import requires_confirmation
def guard_action(action: BrowserAction, report: ActionabilityReport) -> tuple[bool, str]:
    if not report.ok:
        return False, "not_actionable"
    req = requires_confirmation(action)
    if req.required:
        return False, f"confirmation_required:{req.reason}"
    return True, "ok"
