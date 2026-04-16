from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.contracts import CapabilityDescriptor, ModuleManifest, TaskRequest
from ecosystem.registry.tool_contract import ToolAdapterContract, ToolAdapterRegistry


class ModuleManifestRegistry:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        tool_registry: ToolAdapterRegistry | None = None,
    ) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.tool_registry = tool_registry or ToolAdapterRegistry(state_dir=self.state_dir)

    def manifests(self, contracts: list[ToolAdapterContract] | None = None) -> list[ModuleManifest]:
        return self.tool_registry.module_manifests(contracts)

    def resolve_capability(
        self,
        capability: str,
        *,
        contracts: list[ToolAdapterContract] | None = None,
    ) -> dict[str, Any] | None:
        capability_name = str(capability or "").strip()
        if not capability_name:
            return None
        for manifest in self.manifests(contracts):
            for descriptor in manifest.capabilities:
                if descriptor.name != capability_name:
                    continue
                return {
                    "module_manifest": manifest,
                    "capability_descriptor": descriptor,
                }
        return None

    def resolve_task_request(
        self,
        request: TaskRequest,
        *,
        contracts: list[ToolAdapterContract] | None = None,
    ) -> dict[str, Any] | None:
        return self.resolve_capability(request.capability, contracts=contracts)

    def snapshot(self, contracts: list[ToolAdapterContract] | None = None) -> dict[str, Any]:
        manifests = self.manifests(contracts)
        return {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "module_count": len(manifests),
            "capability_count": sum(len(item.capabilities) for item in manifests),
            "items": [self._serialize_manifest(item) for item in manifests],
        }

    def _serialize_manifest(self, manifest: ModuleManifest) -> dict[str, Any]:
        payload = manifest.as_dict()
        payload["capability_inventory"] = [self._serialize_capability(item) for item in manifest.capabilities]
        return payload

    def _serialize_capability(self, descriptor: CapabilityDescriptor) -> dict[str, Any]:
        return asdict(descriptor)
