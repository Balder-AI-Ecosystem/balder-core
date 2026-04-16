from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.self_model import SelfModelIndexer


class SelfRouteIndex:
    def __init__(self, *, root_dir: Path | None = None, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.root_dir = root_dir or settings.root_dir
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "self_model_routes.json"

    def write(self) -> tuple[dict, str]:
        snapshot = SelfModelIndexer(root_dir=self.root_dir, state_dir=self.state_dir).build()
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "root_dir": str(self.root_dir),
            "route_count": snapshot.route_count,
            "items": [asdict(item) for item in snapshot.routes],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload, str(self.path)
