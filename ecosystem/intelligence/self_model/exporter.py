from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class SelfBrainExportResult:
    manifest_path: str
    exported_count: int
    exported_paths: list[str]


class SelfBrainExporter:
    def __init__(
        self,
        *,
        external_brain_dir: Path | None = None,
        state_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.external_brain_dir = Path(external_brain_dir or settings.external_brain_dir)
        self.state_dir = Path(state_dir or settings.state_dir)
        self.manifest_path = self.state_dir / "self_brain_export_manifest.json"

    def export(
        self,
        *,
        inventory_path: str,
        route_index_path: str,
        state_schema_path: str,
        manifest_path: str,
    ) -> SelfBrainExportResult:
        inventory = self._load_json(Path(inventory_path))
        routes = self._load_json(Path(route_index_path))
        state_schema = self._load_json(Path(state_schema_path))
        self_manifest = self._load_json(Path(manifest_path))

        architecture_path = self.external_brain_dir / "self" / "system_map" / "architecture" / "self_model_inventory.json"
        dependencies_path = self.external_brain_dir / "self" / "system_map" / "dependencies" / "self_model_routes.json"
        capability_path = self.external_brain_dir / "self" / "capability" / "runtime_capability.json"
        constraints_path = self.external_brain_dir / "self" / "constraints" / "runtime_state_schema.json"
        for path in (architecture_path, dependencies_path, capability_path, constraints_path):
            path.parent.mkdir(parents=True, exist_ok=True)

        architecture_payload = {
            "generated_at": _utc_now(),
            "artifact": "self_model_inventory",
            "lane": "self",
            "canonical_zone": "self.system_map.architecture",
            "module_count": int(inventory.get("module_count", 0) or 0),
            "route_count": int(inventory.get("route_count", 0) or 0),
            "script_count": int(inventory.get("script_count", 0) or 0),
            "static_page_count": int(inventory.get("static_page_count", 0) or 0),
            "modules": inventory.get("modules", []),
        }
        dependencies_payload = {
            "generated_at": _utc_now(),
            "artifact": "self_model_routes",
            "lane": "self",
            "canonical_zone": "self.system_map.dependencies",
            "route_count": int(routes.get("route_count", 0) or 0),
            "items": routes.get("items", []),
        }
        capability_payload = {
            "generated_at": _utc_now(),
            "artifact": "runtime_capability",
            "lane": "self",
            "canonical_zone": "self.capability",
            "module_count": int(inventory.get("module_count", 0) or 0),
            "route_count": int(inventory.get("route_count", 0) or 0),
            "script_count": int(inventory.get("script_count", 0) or 0),
            "truth_hierarchy": list(self_manifest.get("truth_hierarchy", [])),
        }
        constraints_payload = {
            "generated_at": _utc_now(),
            "artifact": "runtime_state_schema",
            "lane": "self",
            "canonical_zone": "self.constraints",
            "note": "This export only contains the runtime state schema, not live runtime values.",
            "items": state_schema.get("items", []),
        }

        architecture_path.write_text(json.dumps(architecture_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        dependencies_path.write_text(json.dumps(dependencies_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        capability_path.write_text(json.dumps(capability_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        constraints_path.write_text(json.dumps(constraints_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        manifest = {
            "generated_at": _utc_now(),
            "exported_paths": [
                str(architecture_path),
                str(dependencies_path),
                str(capability_path),
                str(constraints_path),
            ],
            "exported_count": 4,
            "note": "Live runtime state remains under runtime/state and is not copied into canonical self-brain artifacts.",
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        return SelfBrainExportResult(
            manifest_path=str(self.manifest_path),
            exported_count=4,
            exported_paths=list(manifest["exported_paths"]),
        )

    def _load_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
