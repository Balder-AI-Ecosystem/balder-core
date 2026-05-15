from __future__ import annotations

import importlib
import sys
from pathlib import Path

from .base import BaseSkill
from .registry import RegisteredSkill


def _split_entrypoint(value: str) -> tuple[str, str]:
    raw = str(value or "").strip()
    if ":" not in raw:
        raise ValueError(f"Invalid entrypoint: {raw}")
    module_name, attribute_name = raw.split(":", 1)
    module_name = module_name.strip()
    attribute_name = attribute_name.strip()
    if not module_name or not attribute_name:
        raise ValueError(f"Invalid entrypoint: {raw}")
    return module_name, attribute_name


def _ensure_skill_path(skill_path: Path) -> None:
    candidates = [skill_path, skill_path / "src"]
    for candidate in candidates:
        resolved = str(candidate.resolve())
        if candidate.exists() and resolved not in sys.path:
            sys.path.insert(0, resolved)


def load_local_plugin_skill(registered_skill: RegisteredSkill) -> BaseSkill:
    if registered_skill.manifest is None:
        raise ValueError(f"Skill {registered_skill.name} does not have a loaded manifest.")
    if registered_skill.mode != "local_plugin":
        raise ValueError(f"Skill {registered_skill.name} is not a local plugin.")
    _ensure_skill_path(registered_skill.path)
    module_name, attribute_name = _split_entrypoint(registered_skill.manifest.entrypoint)
    module = importlib.import_module(module_name)
    factory = getattr(module, attribute_name)
    instance = factory()
    if not isinstance(instance, BaseSkill):
        raise TypeError(f"Entrypoint for {registered_skill.name} did not return BaseSkill.")
    return instance