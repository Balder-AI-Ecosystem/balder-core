from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class HandlerOutcome:
    status: str
    result: dict[str, Any] | None = None
    reason: str = ""
    retryable: bool = False
    suggested_fallback_surface: str | None = None

    @property
    def handled(self) -> bool:
        return self.status == "handled" and isinstance(self.result, dict)
