from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

BrowserIntent = Literal["click", "type", "select", "download", "navigate", "observe"]

BrowserStrategy = Literal[
    "locator_primary",
    "accessibility_primary",
    "cdp_input",
    "extension_telemetry",
    "vision_fallback",
]

RiskLevel = Literal["low", "medium", "high"]


class BrowserActionTarget(BaseModel):
    model_config = ConfigDict(extra="allow")

    role: str = ""
    name: str = ""
    container: str = ""
    selectors: dict[str, Any] = Field(default_factory=dict)
    element_ref: str | None = None


class BrowserAction(BaseModel):
    model_config = ConfigDict(extra="allow")

    action_id: str = ""
    intent: BrowserIntent = "observe"
    target: BrowserActionTarget = Field(default_factory=BrowserActionTarget)
    strategy: BrowserStrategy = "locator_primary"
    risk_level: RiskLevel = "low"
    preconditions: list[str] = Field(default_factory=list)
    postconditions: list[str] = Field(default_factory=list)
    fallbacks: list[str] = Field(default_factory=list)
