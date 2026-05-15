from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ActionHistory:
    entries: list[dict[str, Any]] = field(default_factory=list)

    def append(self, record: dict[str, Any]) -> None:
        self.entries.append(dict(record))
        if len(self.entries) > 200:
            self.entries = self.entries[-200:]
