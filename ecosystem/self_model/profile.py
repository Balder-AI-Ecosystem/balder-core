from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.self_model.indexer import SelfModelIndexer


@dataclass
class SelfProfile:
    generated_at: str
    identity: str
    runtime_surfaces: list[str]
    runtime_lanes: list[str]
    core_capabilities: list[str]
    current_limits: list[str]
    key_artifacts: list[str]
    summary: str


class SelfProfileBuilder:
    def __init__(self, *, root_dir: Path | None = None, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.root_dir = Path(root_dir or settings.root_dir)
        self.state_dir = Path(state_dir or settings.state_dir)
        self.inventory_path = self.state_dir / "self_model_inventory.json"
        self.path = self.state_dir / "self_profile.json"

    def build(self) -> SelfProfile:
        inventory = self._load_inventory()
        surfaces = self._runtime_surfaces(inventory)
        lanes = self._runtime_lanes(inventory)
        capabilities = [
            "chat_turn_orchestration",
            "local_first_retrieval",
            "self_model_lookup",
            "lab_experiment_execution",
            "runtime_observability",
            "dashboard_and_http_chat_surface",
        ]
        limits = [
            "khong_co_cam_bien_vat_ly_hoac_thi_giac_sinh_hoc",
            "self_model_hien_tai_phu_thuoc_vao_inventory_runtime_state_va_docs_local",
            "critical_actions_khong_duoc_tu_execute_trong_chat_lane",
        ]
        artifacts = [
            "docs/ARCHITECTURE.md",
            "docs/SYSTEM_REALITY_MAP.md",
            "runtime/state/self_model_inventory.json",
            "runtime/state/self_model_routes.json",
            "runtime/state/self_model_state_schema.json",
            "runtime/state/self_profile.json",
        ]
        summary = (
            "JARVIS la mot local autonomous AI runtime. "
            "No van hanh qua turn orchestrator, co dashboard HTTP, co self-model inventory, "
            "co local-first knowledge retrieval, va co LAB execution cho experiment an toan."
        )
        return SelfProfile(
            generated_at=datetime.now(timezone.utc).isoformat(),
            identity="local_autonomous_ai_runtime_named_jarvis",
            runtime_surfaces=surfaces,
            runtime_lanes=lanes,
            core_capabilities=capabilities,
            current_limits=limits,
            key_artifacts=artifacts,
            summary=summary,
        )

    def write(self) -> tuple[SelfProfile, str]:
        profile = self.build()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8")
        return profile, str(self.path)

    def render_context(self) -> str:
        profile = self.build()
        lines = [
            "[SELF_UNDERSTANDING_CONTEXT]",
            f"identity={profile.identity}",
            "runtime_surfaces=" + ", ".join(profile.runtime_surfaces),
            "runtime_lanes=" + ", ".join(profile.runtime_lanes),
            "core_capabilities=" + ", ".join(profile.core_capabilities),
            "current_limits=" + ", ".join(profile.current_limits),
            "key_artifacts=" + ", ".join(profile.key_artifacts),
            f"summary={profile.summary}",
        ]
        return "\n".join(lines)

    def _load_inventory(self) -> dict[str, Any]:
        if self.inventory_path.exists():
            try:
                return json.loads(self.inventory_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                pass
        snapshot, _ = SelfModelIndexer(root_dir=self.root_dir, state_dir=self.state_dir).write()
        return asdict(snapshot)

    def _runtime_surfaces(self, inventory: dict[str, Any]) -> list[str]:
        routes = inventory.get("routes", [])
        surfaced = {str(item.get("path") or "").strip() for item in routes if str(item.get("path") or "").strip()}
        preferred = ["/", "/health", "/dashboard", "/dashboard/api/lab", "/chat", "/chat/history"]
        return [item for item in preferred if item in surfaced or item == "/dashboard"]

    def _runtime_lanes(self, inventory: dict[str, Any]) -> list[str]:
        modules = inventory.get("modules", [])
        lanes = sorted({str(item.get("live_lane") or "").strip() for item in modules if str(item.get("live_lane") or "").strip()})
        return lanes or ["entry", "core", "knowledge", "observability"]
