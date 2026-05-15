from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ecosystem.config import get_settings

from .base import SkillCapability, SkillManifest
from .service_dispatch import probe_registered_service_health, service_health_is_ready


def _is_path_within_root(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _safe_expand_skill_path(raw: str, allowed_roots: tuple[Path, ...]) -> Path:
    cleaned = str(raw or "").strip()
    if not cleaned:
        raise ValueError("missing_path")
    expanded = Path(os.path.expandvars(cleaned)).resolve()
    for root in allowed_roots:
        if _is_path_within_root(expanded, root.resolve()):
            return expanded
    allowed = ", ".join(str(root) for root in allowed_roots)
    raise ValueError(f"path_outside_allowed_roots:{expanded} not in [{allowed}]")


def _parse_version_parts(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for token in str(value or "").strip().split("."):
        token = token.strip()
        if not token:
            parts.append(0)
            continue
        digits = "".join(ch for ch in token if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts)


def _compare_versions(left: str, right: str) -> int:
    left_parts = list(_parse_version_parts(left))
    right_parts = list(_parse_version_parts(right))
    size = max(len(left_parts), len(right_parts))
    left_parts.extend([0] * (size - len(left_parts)))
    right_parts.extend([0] * (size - len(right_parts)))
    if left_parts < right_parts:
        return -1
    if left_parts > right_parts:
        return 1
    return 0


def version_in_range(version: str, spec: str) -> bool:
    clauses = [item.strip() for item in str(spec or "").split(",") if item.strip()]
    if not clauses:
        return True
    for clause in clauses:
        if clause.startswith(">="):
            if _compare_versions(version, clause[2:].strip()) < 0:
                return False
            continue
        if clause.startswith("<="):
            if _compare_versions(version, clause[2:].strip()) > 0:
                return False
            continue
        if clause.startswith(">"):
            if _compare_versions(version, clause[1:].strip()) <= 0:
                return False
            continue
        if clause.startswith("<"):
            if _compare_versions(version, clause[1:].strip()) >= 0:
                return False
            continue
        if clause.startswith("=="):
            if _compare_versions(version, clause[2:].strip()) != 0:
                return False
            continue
        if _compare_versions(version, clause) != 0:
            return False
    return True


@dataclass
class RegisteredSkill:
    name: str
    path: Path
    manifest_path: Path
    mode: str
    enabled: bool
    core_api: str
    manifest: SkillManifest | None = None
    status: str = "disabled"
    issues: list[str] | None = None
    service_health: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": str(self.path),
            "manifest": str(self.manifest_path),
            "mode": self.mode,
            "enabled": self.enabled,
            "core_api": self.core_api,
            "status": self.status,
            "issues": list(self.issues or []),
            "capabilities": list(self.manifest.capability_ids() if self.manifest else []),
            "service": dict(self.manifest.service if self.manifest else {}),
            "service_health": dict(self.service_health or {}),
        }


class SkillRepoRegistry:
    def __init__(
        self,
        *,
        registry_path: Path | None = None,
        core_api_version: str = "1.0.0",
        probe_service_health: bool = True,
        service_probe_timeout_seconds: float = 2.0,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.registry_path = registry_path or (settings.root_dir / "config" / "skills_registry.yaml")
        self.core_api_version = str(core_api_version or "1.0.0")
        self.probe_service_health = bool(probe_service_health)
        self.service_probe_timeout_seconds = max(0.1, float(service_probe_timeout_seconds or 2.0))
        # Ensure AUTOBOT_SKILLS_ROOT is set so ${AUTOBOT_SKILLS_ROOT} expands in YAML paths.
        # Default to the parent of the core repo root (sibling layout: D:\Autobot\<core> + D:\Autobot\skill-*).
        if not os.environ.get("AUTOBOT_SKILLS_ROOT"):
            os.environ["AUTOBOT_SKILLS_ROOT"] = str(settings.root_dir.parent)

    def load(self) -> list[RegisteredSkill]:
        payload = self._read_yaml(self.registry_path)
        items = payload.get("skills") if isinstance(payload, dict) else []
        if not isinstance(items, list):
            return []
        return [self._load_registered_skill(item) for item in items if isinstance(item, dict)]

    def resolve_capability(self, capability: str) -> RegisteredSkill | None:
        capability_name = str(capability or "").strip()
        if not capability_name:
            return None
        for item in self.load():
            if item.status != "enabled" or item.manifest is None:
                continue
            if capability_name in item.manifest.capability_ids():
                return item
        return None

    def capability_index(self) -> dict[str, str]:
        index: dict[str, str] = {}
        for item in self.load():
            if item.status != "enabled" or item.manifest is None:
                continue
            for capability in item.manifest.capability_ids():
                index[capability] = item.name
        return index

    def snapshot(self) -> dict[str, Any]:
        skills = self.load()
        return {
            "registry_path": str(self.registry_path),
            "core_api_version": self.core_api_version,
            "skill_count": len(skills),
            "enabled_skill_count": sum(1 for item in skills if item.status == "enabled"),
            "capability_count": sum(len(item.manifest.capability_ids()) for item in skills if item.manifest),
            "items": [item.as_dict() for item in skills],
        }

    def _allowed_skill_roots(self) -> tuple[Path, ...]:
        trusted_roots: list[Path] = [self.settings.root_dir.parent.resolve(), self.settings.root_dir.resolve()]
        registry_root = self.registry_path.resolve().parent
        if registry_root not in trusted_roots:
            trusted_roots.insert(0, registry_root)
        env_root_raw = str(os.environ.get("AUTOBOT_SKILLS_ROOT") or "").strip()
        if env_root_raw:
            env_root = Path(os.path.expandvars(env_root_raw)).resolve()
            if any(_is_path_within_root(env_root, root) for root in trusted_roots) and env_root not in trusted_roots:
                trusted_roots.insert(0, env_root)
        return tuple(trusted_roots)

    def _load_registered_skill(self, payload: dict[str, Any]) -> RegisteredSkill:
        name = str(payload.get("name") or "").strip()
        path_raw = str(payload.get("path") or "").strip()
        manifest_raw = str(payload.get("manifest") or "").strip()
        path = Path(os.path.expandvars(path_raw)) if path_raw else Path()
        manifest_path = Path(os.path.expandvars(manifest_raw)) if manifest_raw else Path()
        mode = str(payload.get("mode") or "").strip()
        enabled = bool(payload.get("enabled", False))
        core_api = str(payload.get("core_api") or "").strip()
        issues: list[str] = []
        status = "disabled"
        manifest: SkillManifest | None = None
        service_health: dict[str, Any] | None = None

        if not name:
            issues.append("missing_name")
        if not path_raw:
            issues.append("missing_path")
        if not manifest_raw:
            issues.append("missing_manifest")
        if mode not in {"local_plugin", "service"}:
            issues.append(f"invalid_mode:{mode}")
        if not enabled:
            status = "disabled"
        elif not path_raw or not manifest_raw:
            status = "blocked"
        else:
            try:
                allowed_roots = self._allowed_skill_roots()
                path = _safe_expand_skill_path(path_raw, allowed_roots)
                manifest_path = _safe_expand_skill_path(manifest_raw, allowed_roots)
            except ValueError as exc:
                issues.append(f"unsafe_path:{exc}")
                status = "blocked"
            else:
                if not path.exists():
                    issues.append("missing_path")
                    status = "blocked"
                elif not manifest_path.exists():
                    issues.append("missing_manifest")
                    status = "blocked"
                else:
                    manifest = self._load_manifest(manifest_path)
                    if manifest is None:
                        issues.append("invalid_manifest")
                        status = "blocked"
                    else:
                        if manifest.name != name:
                            issues.append("registry_manifest_name_mismatch")
                        if manifest.mode != mode:
                            issues.append("registry_manifest_mode_mismatch")
                        if not version_in_range(self.core_api_version, manifest.core_api):
                            issues.append("core_api_incompatible")
                        issues.extend(manifest.validate())
                        status = "enabled" if not issues else "blocked"
                        if status == "enabled" and mode == "service" and self.probe_service_health:
                            service_health = self._probe_service_health(
                                RegisteredSkill(
                                    name=name,
                                    path=path,
                                    manifest_path=manifest_path,
                                    mode=mode,
                                    enabled=enabled,
                                    core_api=core_api,
                                    manifest=manifest,
                                    status=status,
                                    issues=list(issues),
                                )
                            )
                            if not self._service_health_is_ready(service_health):
                                issues.append("service_unreachable")
                                status = "degraded"

        return RegisteredSkill(
            name=name,
            path=path,
            manifest_path=manifest_path,
            mode=mode,
            enabled=enabled,
            core_api=core_api,
            manifest=manifest,
            status=status,
            issues=issues,
            service_health=service_health,
        )

    def _probe_service_health(self, registered_skill: RegisteredSkill) -> dict[str, Any]:
        return probe_registered_service_health(
            registered_skill,
            timeout_seconds=self.service_probe_timeout_seconds,
        )

    @staticmethod
    def _service_health_is_ready(payload: dict[str, Any] | None) -> bool:
        return service_health_is_ready(payload)

    def _load_manifest(self, path: Path) -> SkillManifest | None:
        payload = self._read_yaml(path)
        if not isinstance(payload, dict):
            return None
        capability_payloads = payload.get("capabilities") if isinstance(payload.get("capabilities"), list) else []
        capabilities = [
            SkillCapability(
                id=str(item.get("id") or "").strip(),
                description=str(item.get("description") or "").strip(),
                input_schema=dict(item.get("input_schema") or {}),
                output_schema=dict(item.get("output_schema") or {}),
                risk_level=str(item.get("risk_level") or "low").strip(),
                confirmation_required=bool(item.get("confirmation_required", False)),
                retry_policy=str(item.get("retry_policy") or "none").strip(),
                observability_events=list(item.get("observability_events") or []),
            )
            for item in capability_payloads
            if isinstance(item, dict)
        ]
        return SkillManifest(
            name=str(payload.get("name") or "").strip(),
            version=str(payload.get("version") or "").strip(),
            mode=str(payload.get("mode") or "").strip(),
            entrypoint=str(payload.get("entrypoint") or "").strip(),
            core_api=str(payload.get("core_api") or "").strip(),
            capabilities=capabilities,
            permissions=dict(payload.get("permissions") or {}),
            healthcheck=dict(payload.get("healthcheck") or {}),
            timeout_ms=int(payload.get("timeout_ms") or 0),
            enabled_by_default=bool(payload.get("enabled_by_default", True)),
            service=dict(payload.get("service") or {}),
        )

    @staticmethod
    def _read_yaml(path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        with path.open("r", encoding="utf-8") as handle:
            payload = yaml.safe_load(handle) or {}
        return payload if isinstance(payload, dict) else {}