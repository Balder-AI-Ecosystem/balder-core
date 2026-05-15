from __future__ import annotations

from ..schemas.action_schema import BrowserStrategy


def fallback_strategy_order() -> list[BrowserStrategy]:
    return [
        "locator_primary",
        "accessibility_primary",
        "cdp_input",
        "extension_telemetry",
        "vision_fallback",
    ]
