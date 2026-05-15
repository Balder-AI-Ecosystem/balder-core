from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.governance_layer.policies.promotion import PromotionGate
from ecosystem.observability.events import read_recent_events


class ControlPlaneModule:
    def __init__(
        self,
        *,
        settings=None,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        promotion_gate: PromotionGate | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.state_dir = state_dir or self.settings.state_dir
        self.outputs_dir = outputs_dir or self.settings.outputs_dir
        self.promotion_gate = promotion_gate or PromotionGate(
            state_dir=self.state_dir,
            outputs_dir=self.outputs_dir,
        )

    def governance_snapshot(self) -> dict[str, Any]:
        canary = self.promotion_gate.snapshot_canary()
        latest_decision = self._read_json(self.state_dir / "latest_promotion_decision.json")
        return {
            "updated_at": str(canary.get("updated_at") or latest_decision.get("updated_at") or "").strip()
            or datetime.now(timezone.utc).isoformat(),
            "status": str(canary.get("status") or "idle"),
            "canary": canary,
            "latest_decision": latest_decision,
        }

    def serving_snapshot(self) -> dict[str, Any]:
        model_role_registry = self._read_json(self.state_dir / "model_role_registry.json")
        serving_policy = self._read_json(self.state_dir / "serving_policy.json")
        context_budgets = self._read_json(self.state_dir / "context_budgets.json")
        return {
            "model_role_registry": model_role_registry,
            "serving_policy": serving_policy,
            "context_budgets": context_budgets,
            "model_role_count": len(list(model_role_registry.get("items") or [])),
            "context_budget_count": len(list(context_budgets.get("items") or [])),
        }

    def observability_snapshot(self, *, recent_event_limit: int = 12) -> dict[str, Any]:
        recent_events = read_recent_events(limit=recent_event_limit)
        return {
            "events_log_path": str(self.settings.logs_dir / "events.jsonl"),
            "recent_event_count": len(recent_events),
            "recent_events": recent_events,
        }

    def self_model_snapshot(self) -> dict[str, Any]:
        inventory = self._read_json(self.state_dir / "self_model_inventory.json")
        routes = self._read_json(self.state_dir / "self_model_routes.json")
        state_schema = self._read_json(self.state_dir / "self_model_state_schema.json")
        manifest = self._read_json(self.state_dir / "self_model_manifest.json")
        return {
            "inventory": inventory,
            "routes": routes,
            "state_schema": state_schema,
            "manifest": manifest,
            "module_count": int((inventory.get("module_count") or 0)),
            "route_count": int((inventory.get("route_count") or len(list(routes.get("items") or []))) or 0),
        }

    def config_snapshot(self) -> dict[str, Any]:
        return {
            "runtime_dir": str(self.settings.runtime_dir),
            "state_dir": str(self.settings.state_dir),
            "outputs_dir": str(self.settings.outputs_dir),
            "runtime_timezone": self.settings.runtime_timezone,
            "execution_enabled": self.settings.execution_enabled,
            "model_num_ctx": self.settings.model_num_ctx,
            "lab_sandbox_mode": self.settings.lab_sandbox_mode,
            "service_host": self.settings.service_host,
            "service_port": self.settings.service_port,
            "research_source_count": len(self.settings.research_source_ids),
        }

    def runtime_snapshot(self) -> dict[str, Any]:
        governance = self.governance_snapshot()
        serving = self.serving_snapshot()
        observability = self.observability_snapshot()
        self_model = self.self_model_snapshot()
        config = self.config_snapshot()
        updated_at = str(governance.get("updated_at") or "").strip() or datetime.now(timezone.utc).isoformat()
        canary_status = str((governance.get("canary") or {}).get("status") or "idle")
        model_role_count = int(serving.get("model_role_count") or 0)
        recent_event_count = int(observability.get("recent_event_count") or 0)
        route_count = int(self_model.get("route_count") or 0)
        return {
            "updated_at": updated_at,
            "status": "available",
            "available": True,
            "detail": (
                f"canary={canary_status} | model_roles={model_role_count} | "
                f"recent_events={recent_event_count} | self_routes={route_count}"
            ),
            "counters": {
                "model_role_count": model_role_count,
                "context_budget_count": int(serving.get("context_budget_count") or 0),
                "recent_event_count": recent_event_count,
                "self_model_module_count": int(self_model.get("module_count") or 0),
                "self_model_route_count": route_count,
                "research_source_count": int(config.get("research_source_count") or 0),
            },
            "governance": governance,
            "serving": serving,
            "observability": observability,
            "self_model": self_model,
            "config": config,
        }

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="control_plane",
            module_version="0.1.0",
            enabled=True,
            owner="control-plane",
            capabilities=[
                CapabilityDescriptor(
                    name="control_plane.governance",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["EVAL_GOVERNANCE"],
                ),
                CapabilityDescriptor(
                    name="control_plane.observability",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["ANALYSIS", "REASONING"],
                ),
                CapabilityDescriptor(
                    name="control_plane.serving",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["RUNTIME_COMPUTE_PROFILE"],
                ),
                CapabilityDescriptor(
                    name="control_plane.config",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=15,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["RUNTIME_PREFLIGHT"],
                ),
                CapabilityDescriptor(
                    name="control_plane.self_model",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["SELF_AUDIT"],
                ),
            ],
            health_endpoint="control_plane.health_snapshot",
            task_types=[
                "control_plane.governance",
                "control_plane.observability",
                "control_plane.serving",
                "control_plane.config",
                "control_plane.self_model",
            ],
            status="available",
            auth_status="not_required",
        )

    def health_snapshot(self) -> HealthSnapshot:
        runtime = self.runtime_snapshot()
        return HealthSnapshot(
            status=str(runtime.get("status") or "unknown"),
            available=bool(runtime.get("available")),
            updated_at=str(runtime.get("updated_at") or None),
            detail=str(runtime.get("detail") or ""),
            counters=dict(runtime.get("counters") or {}),
            evidence={
                "governance": runtime.get("governance") or {},
                "serving": runtime.get("serving") or {},
            },
        )

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}
