from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .agent_history import BrowserAgentHistory, BrowserHistoryStep
from ..schemas.page_state_schema import BrowserPageState
from ..schemas.result_schema import BrowserActionResult


@dataclass
class BrowserSessionStore:
    current_page: BrowserPageState | None = None
    last_resolved_ref: str | None = None
    recent_failures: list[str] = field(default_factory=list)
    success_patterns: list[str] = field(default_factory=list)
    history: BrowserAgentHistory = field(default_factory=BrowserAgentHistory)
    extra: dict[str, Any] = field(default_factory=dict)

    def update_page(self, page: BrowserPageState) -> None:
        self.current_page = page

    def note_failure(self, message: str) -> None:
        self.recent_failures.append(message)
        if len(self.recent_failures) > 50:
            self.recent_failures = self.recent_failures[-50:]

    def note_success_pattern(self, pattern: str) -> None:
        self.success_patterns.append(pattern)
        if len(self.success_patterns) > 100:
            self.success_patterns = self.success_patterns[-100:]

    def record_action_result(
        self,
        *,
        action_name: str,
        result: BrowserActionResult | dict[str, Any],
        action: dict[str, Any] | None = None,
        screenshot_path: str = "",
        model_output: dict[str, Any] | None = None,
        max_items: int = 50,
    ) -> BrowserHistoryStep:
        normalized_result = (
            result if isinstance(result, BrowserActionResult) else BrowserActionResult(**dict(result))
        )
        page = self.current_page
        step = BrowserHistoryStep(
            url=page.url if page else "",
            title=page.title if page else "",
            action_name=action_name,
            action=dict(action or {}),
            result=normalized_result,
            screenshot_path=screenshot_path,
            extracted_content=normalized_result.extracted_content,
            error=normalized_result.error,
            model_output=dict(model_output or {}),
            duration_ms=normalized_result.duration_ms,
        )
        self.history.add_step(step, max_items=max_items)
        if normalized_result.status == "failed":
            self.note_failure(normalized_result.error or normalized_result.detail)
        return step
