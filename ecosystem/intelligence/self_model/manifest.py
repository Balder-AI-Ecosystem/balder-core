from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


class SelfModelManifestWriter:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "self_model_manifest.json"

    def write(
        self,
        *,
        inventory_path: str,
        route_index_path: str,
        state_schema_path: str,
        inventory_summary: dict[str, Any],
    ) -> tuple[dict[str, Any], str]:
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "inventory_path": inventory_path,
            "route_index_path": route_index_path,
            "state_schema_path": state_schema_path,
            "module_count": int(inventory_summary.get("module_count", 0) or 0),
            "route_count": int(inventory_summary.get("route_count", 0) or 0),
            "script_count": int(inventory_summary.get("script_count", 0) or 0),
            "static_page_count": int(inventory_summary.get("static_page_count", 0) or 0),
            "truth_hierarchy": [
                "filesystem_source_code",
                "runtime_state",
                "config",
                "tests_and_evals",
                "graph_system",
                "execution_traces",
                "docs",
                "external_brain_summaries",
            ],
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload, str(self.path)
