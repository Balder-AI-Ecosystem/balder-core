from __future__ import annotations

from typing import Literal

ExecutionLane = Literal["playwright", "cdp", "extension", "vision"]


def choose_execution_lane(
    *,
    structured_path_available: bool,
    playwright_installed: bool,
    prefer_playwright_for_dom: bool = True,
) -> ExecutionLane:
    """Selection policy: Playwright first for structured DOM when available; CDP deep control second."""

    if structured_path_available and prefer_playwright_for_dom and playwright_installed:
        return "playwright"
    if structured_path_available:
        return "cdp"
    return "extension"


def choose_fallback_lane(current: ExecutionLane) -> ExecutionLane:
    order: list[ExecutionLane] = ["playwright", "cdp", "extension", "vision"]
    if current not in order:
        return "extension"
    i = order.index(current)
    return order[min(i + 1, len(order) - 1)]
