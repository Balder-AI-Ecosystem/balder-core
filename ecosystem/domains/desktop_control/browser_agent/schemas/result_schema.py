from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ActionStatus = Literal["completed", "failed", "blocked", "skipped"]


class BrowserActionResult(BaseModel):
    """Normalized browser action result contract inspired by browser-use ActionResult."""

    model_config = ConfigDict(extra="allow")

    status: ActionStatus = "completed"
    detail: str = ""
    extracted_content: str = ""
    evidence: dict[str, Any] = Field(default_factory=dict)
    error: str = ""
    include_in_memory: bool = True
    sensitive_data_redacted: bool = False
    duration_ms: int = 0

    @classmethod
    def completed(
        cls,
        detail: str = "",
        *,
        evidence: dict[str, Any] | None = None,
        extracted_content: str = "",
        duration_ms: int = 0,
    ) -> "BrowserActionResult":
        return cls(
            status="completed",
            detail=detail,
            evidence=dict(evidence or {}),
            extracted_content=extracted_content,
            duration_ms=max(0, int(duration_ms)),
        )

    @classmethod
    def failed(
        cls,
        detail: str,
        *,
        error: str = "",
        evidence: dict[str, Any] | None = None,
        duration_ms: int = 0,
    ) -> "BrowserActionResult":
        return cls(
            status="failed",
            detail=detail,
            error=error or detail,
            evidence=dict(evidence or {}),
            duration_ms=max(0, int(duration_ms)),
        )

    def to_tool_result(self) -> dict[str, Any]:
        return self.model_dump()
