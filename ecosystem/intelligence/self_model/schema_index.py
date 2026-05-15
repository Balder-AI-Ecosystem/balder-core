from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


class SelfStateSchemaIndex:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "self_model_state_schema.json"

    def write(self) -> tuple[dict[str, Any], str]:
        items = []
        for path in sorted(self.state_dir.glob("*.json")):
            summary = self._summarize_file(path)
            if summary is not None:
                items.append(summary)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "state_dir": str(self.state_dir),
            "file_count": len(items),
            "items": items,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload, str(self.path)

    def _summarize_file(self, path: Path) -> dict[str, Any] | None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return None

        top_level_keys: list[str] = []
        value_types: dict[str, str] = {}
        if isinstance(payload, dict):
            for key, value in payload.items():
                top_level_keys.append(str(key))
                value_types[str(key)] = self._type_name(value)
        return {
            "path": str(path),
            "name": path.name,
            "top_level_keys": top_level_keys,
            "value_types": value_types,
        }

    def _type_name(self, value: Any) -> str:
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "bool"
        if isinstance(value, int):
            return "int"
        if isinstance(value, float):
            return "float"
        if isinstance(value, str):
            return "str"
        if isinstance(value, list):
            return "list"
        if isinstance(value, dict):
            return "dict"
        return type(value).__name__
