from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ..schemas.result_schema import BrowserActionResult


class BrowserHistoryStep(BaseModel):
    model_config = ConfigDict(extra="allow")

    url: str = ""
    title: str = ""
    action_name: str = ""
    action: dict[str, Any] = Field(default_factory=dict)
    result: BrowserActionResult = Field(default_factory=BrowserActionResult)
    screenshot_path: str = ""
    extracted_content: str = ""
    error: str = ""
    model_output: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int = 0


class BrowserAgentHistory(BaseModel):
    model_config = ConfigDict(extra="allow")

    steps: list[BrowserHistoryStep] = Field(default_factory=list)
    final_result: str = ""
    done: bool = False
    success: bool = False
    total_duration_ms: int = 0
    structured_output: dict[str, Any] = Field(default_factory=dict)

    def add_step(self, step: BrowserHistoryStep, *, max_items: int = 50) -> None:
        self.steps.append(step)
        if len(self.steps) > max_items:
            self.steps = self.steps[-max_items:]
        self.total_duration_ms += max(0, int(step.duration_ms or step.result.duration_ms or 0))

    def visited_urls(self) -> list[str]:
        urls: list[str] = []
        for step in self.steps:
            if step.url and step.url not in urls:
                urls.append(step.url)
        return urls

    def action_names(self) -> list[str]:
        return [step.action_name for step in self.steps if step.action_name]

    def errors(self) -> list[str]:
        out: list[str] = []
        for step in self.steps:
            error = step.error or step.result.error
            if error:
                out.append(error)
        return out

    def extracted_contents(self) -> list[str]:
        out: list[str] = []
        for step in self.steps:
            content = step.extracted_content or step.result.extracted_content
            if content:
                out.append(content)
        return out
