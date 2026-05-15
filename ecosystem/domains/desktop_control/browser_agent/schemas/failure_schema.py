from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FailureCategory = Literal[
    "verification_failed",
    "timeout",
    "ambiguous_target",
    "not_actionable",
    "popup_interrupted",
    "download_not_started",
]

FailureStage = Literal["observe", "resolve", "execute", "verify"]


class BrowserFailureReport(BaseModel):
    model_config = ConfigDict(extra="allow")

    failure_category: FailureCategory = "verification_failed"
    stage: FailureStage = "execute"
    detail: str = ""
    recovery_attempts: list[dict[str, Any]] = Field(default_factory=list)
    safe_to_retry: bool = True
