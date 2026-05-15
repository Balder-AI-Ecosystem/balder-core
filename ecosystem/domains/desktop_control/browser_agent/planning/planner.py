from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class BrowserStepPlan:
    steps: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


def plan_stub(goal: str) -> BrowserStepPlan:
    return BrowserStepPlan(steps=["observe", "resolve", "execute", "verify"], meta={"goal": goal})
