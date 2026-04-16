from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class SourceHealthRecord:
    source_id: str
    label: str
    source_type: str
    trust_score: float
    status: str
    last_checked_at: str
    last_success_at: str | None
    harvested_count: int
    accepted_count: int
    rejected_count: int
    error_count: int
    last_error: str | None
    requires_triage: bool


class SourceHealthMonitor:
    def __init__(self, *, state_dir: Path) -> None:
        self.state_dir = state_dir

    def write(
        self,
        records: list[SourceHealthRecord],
        *,
        path: Path | None = None,
    ) -> str:
        target = path or (self.state_dir / "source_health.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "items": [asdict(item) for item in records],
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(target)

    def write_rejections(
        self,
        rejected_items: list[dict[str, Any]],
        *,
        path: Path | None = None,
    ) -> str:
        target = path or (self.state_dir / "rejected_signals.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "items": rejected_items,
        }
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(target)
