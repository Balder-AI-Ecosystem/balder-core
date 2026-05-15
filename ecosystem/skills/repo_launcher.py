from __future__ import annotations

import os
import runpy
import sys
from pathlib import Path

from ecosystem.config import get_settings

from .registry import SkillRepoRegistry


def resolve_skill_repo_path(
    skill_name: str,
    *,
    env_var: str | None = None,
    registry_path: Path | None = None,
    fallback_path: Path | None = None,
) -> Path | None:
    env_name = str(env_var or "").strip()
    if env_name:
        env_value = str(os.getenv(env_name) or "").strip()
        if env_value:
            candidate = Path(env_value)
            if candidate.exists():
                return candidate

    registry = SkillRepoRegistry(registry_path=registry_path, probe_service_health=False)
    for registered in registry.load():
        if registered.name != skill_name:
            continue
        if registered.path.exists():
            return registered.path

    candidate = Path(fallback_path) if fallback_path is not None else _default_skill_repo_path(skill_name)
    if candidate.exists():
        return candidate
    return None


def run_skill_repo_script_main(
    relative_script_path: str,
    *,
    skill_name: str = "skill-lab",
    env_var: str = "JARVIS_SKILL_LAB_PATH",
    registry_path: Path | None = None,
    fallback_path: Path | None = None,
    argv: list[str] | None = None,
) -> int | None:
    repo_path = resolve_skill_repo_path(
        skill_name,
        env_var=env_var,
        registry_path=registry_path,
        fallback_path=fallback_path,
    )
    if repo_path is None:
        return None
    script_path = (repo_path / relative_script_path).resolve()
    if not script_path.exists() or not script_path.is_file():
        return None

    original_argv = list(sys.argv)
    delegated_argv = list(argv) if argv is not None else original_argv[1:]
    try:
        sys.argv = [str(script_path), *delegated_argv]
        try:
            runpy.run_path(str(script_path), run_name="__main__")
        except SystemExit as exc:
            return _coerce_exit_code(exc.code)
    finally:
        sys.argv = original_argv
    return 0


def _default_skill_repo_path(skill_name: str) -> Path:
    settings = get_settings()
    return Path(settings.root_dir).resolve().parent / str(skill_name or "").strip()


def _coerce_exit_code(value: object) -> int:
    if value is None:
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    return 1