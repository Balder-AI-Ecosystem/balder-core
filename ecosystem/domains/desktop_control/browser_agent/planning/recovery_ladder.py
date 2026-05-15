from __future__ import annotations

from typing import Any

RecoveryLevel = int


def next_recovery_level(current: int | None) -> int:
    if current is None:
        return 1
    return min(4, int(current) + 1)


def plan_recovery(level: int, *, failure_detail: str) -> dict[str, Any]:
    """Four-level ladder: re-snapshot -> alternate locator/wait -> mode switch -> safe escalate."""

    if level == 1:
        return {"level": 1, "action": "requery_snapshot", "detail": failure_detail}
    if level == 2:
        return {"level": 2, "action": "alternate_locator_or_wait", "detail": failure_detail}
    if level == 3:
        return {
            "level": 3,
            "action": "mode_switch",
            "detail": failure_detail,
            "order": ["accessibility", "dom", "cdp", "vision"],
        }
    return {"level": 4, "action": "escalate_safe", "detail": failure_detail}
