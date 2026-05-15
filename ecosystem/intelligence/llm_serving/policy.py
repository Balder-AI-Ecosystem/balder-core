from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ecosystem.config.settings import CONFIG_DIR, get_settings


@dataclass
class ModelRole:
    role_id: str
    logical_role: str
    physical_model: str
    quality_tier: str
    cost_tier: str
    latency_tier: str


@dataclass
class ServingPolicy:
    policy_id: str
    enable_prefix_cache: bool
    enable_spec_decode: bool
    num_ctx: int
    keep_alive: str
    max_parallel_jobs: int


class ServingPolicyBuilder:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir

    def build(self, compute_profile) -> tuple[list[ModelRole], str, ServingPolicy, str]:
        config = self._read_json(CONFIG_DIR / "models.json")
        runtime_cfg = self._read_json(CONFIG_DIR / "runtime.json")
        physical = config.get("physical_models", {}) if isinstance(config.get("physical_models"), dict) else {}
        roles_cfg = config.get("roles", {}) if isinstance(config.get("roles"), dict) else {}

        registry = []
        for logical_role, physical_model in roles_cfg.items():
            metadata = physical.get(physical_model, {})
            registry.append(
                ModelRole(
                    role_id=logical_role,
                    logical_role=logical_role,
                    physical_model=str(physical_model),
                    quality_tier=str(metadata.get("quality_tier") or self._estimate_quality(physical_model)),
                    cost_tier=str(metadata.get("cost_tier") or self._estimate_cost(physical_model)),
                    latency_tier=str(metadata.get("latency_tier") or self._estimate_latency(physical_model)),
                )
            )

        registry_path = self.state_dir / "model_role_registry.json"
        registry_path.write_text(json.dumps({"items": [asdict(item) for item in registry]}, ensure_ascii=False, indent=2), encoding="utf-8")

        serving_cfg = runtime_cfg.get("serving_policy", {}) if isinstance(runtime_cfg.get("serving_policy"), dict) else {}
        policy = ServingPolicy(
            policy_id=f"policy-{compute_profile.profile_id}",
            enable_prefix_cache=bool(serving_cfg.get("enable_prefix_cache", self.settings.model_num_ctx >= 8192 and compute_profile.server_available)),
            enable_spec_decode=bool(serving_cfg.get("enable_spec_decode", False)),
            num_ctx=self.settings.model_num_ctx,
            keep_alive=self.settings.model_keep_alive,
            max_parallel_jobs=int(serving_cfg.get("max_parallel_jobs", 1 if compute_profile.ram_gb < 24 else 2)),
        )
        policy_path = self.state_dir / "serving_policy.json"
        policy_path.write_text(json.dumps(asdict(policy), ensure_ascii=False, indent=2), encoding="utf-8")
        return registry, str(registry_path), policy, str(policy_path)

    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _estimate_quality(self, model_name: str) -> str:
        lowered = str(model_name).lower()
        if ":14b" in lowered or ":32b" in lowered or ":70b" in lowered:
            return "high"
        if ":4b" in lowered or ":8b" in lowered:
            return "medium"
        return "fast"

    def _estimate_cost(self, model_name: str) -> str:
        lowered = str(model_name).lower()
        if ":32b" in lowered or ":70b" in lowered:
            return "high"
        if ":14b" in lowered or ":8b" in lowered:
            return "medium"
        return "low"

    def _estimate_latency(self, model_name: str) -> str:
        lowered = str(model_name).lower()
        if ":32b" in lowered or ":70b" in lowered:
            return "high"
        if ":14b" in lowered or ":8b" in lowered:
            return "medium"
        return "low"
