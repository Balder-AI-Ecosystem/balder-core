from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..schemas.session_schema import BrowserDomainPolicy
from ..tool_registry import SENSITIVE_BROWSER_ACTIONS, browser_action_risk_class
from .sensitive_data import redact_sensitive_data

CONFIRMATION_ACTIONS = {
    "click",
    "input",
    "upload_file",
    "send_keys",
    "evaluate_js",
    "close_tab",
    "select_dropdown",
}


@dataclass
class BrowserActionRequestPolicy:
    action: str
    target_url: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    allowed_domains: list[str] = field(default_factory=list)
    prohibited_domains: list[str] = field(default_factory=list)
    user_confirmed: bool = False
    has_sensitive_data: bool = False


@dataclass
class BrowserActionPolicyDecision:
    allowed: bool
    requires_confirmation: bool
    reason: str
    risk_class: str
    sanitized_parameters: dict[str, Any] = field(default_factory=dict)


def evaluate_browser_action_policy(request: BrowserActionRequestPolicy) -> BrowserActionPolicyDecision:
    action = str(request.action or "").strip()
    risk_class = browser_action_risk_class(action)
    domain_policy = BrowserDomainPolicy(
        allowed_domains=list(request.allowed_domains or []),
        prohibited_domains=list(request.prohibited_domains or []),
    )
    if request.target_url and not domain_policy.is_allowed(request.target_url):
        return BrowserActionPolicyDecision(
            allowed=False,
            requires_confirmation=False,
            reason="domain_policy_block",
            risk_class=risk_class,
            sanitized_parameters=redact_sensitive_data(request.parameters),
        )

    sensitive = bool(request.has_sensitive_data or action in SENSITIVE_BROWSER_ACTIONS)
    requires_confirmation = action in CONFIRMATION_ACTIONS or sensitive or risk_class in {
        "external_side_effect",
        "external_write",
    }
    if requires_confirmation and not request.user_confirmed:
        return BrowserActionPolicyDecision(
            allowed=False,
            requires_confirmation=True,
            reason="confirmation_required",
            risk_class=risk_class,
            sanitized_parameters=redact_sensitive_data(request.parameters),
        )

    return BrowserActionPolicyDecision(
        allowed=True,
        requires_confirmation=requires_confirmation,
        reason="ok",
        risk_class=risk_class,
        sanitized_parameters=redact_sensitive_data(request.parameters) if sensitive else dict(request.parameters),
    )
