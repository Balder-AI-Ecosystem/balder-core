from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings

from .repo_view import DEFAULT_MODULE_SPECS, MODULE_RELATIONSHIPS, ModuleSpec


IGNORED_SCOPE_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "venv",
}
MODE_ALIASES = {
    "fix": "module_fix",
    "repair": "module_fix",
    "change": "module_fix",
    "review": "module_review",
    "audit": "repo_audit",
    "survey": "repo_survey",
    "map": "repo_survey",
}
MODULE_HINTS: dict[str, tuple[str, ...]] = {
    "apps_surface": ("api", "dashboard", "repo graph ui", "fastapi", "endpoint", "cli", "apps"),
    "browser_automation": ("browser", "desktop", "gui", "extension", "cdp", "click", "fill", "form", "registration"),
    "channel_gateway": ("telegram", "zalo", "channel", "gateway", "transport"),
    "cognition_router": ("intent", "router", "classification", "analyze intent", "cognition"),
    "connectors": ("connector", "google", "gmail", "drive", "calendar", "workspace"),
    "contracts_config": ("contract", "manifest", "settings", "config", "schema"),
    "control_plane": ("policy", "registry", "governance", "promotion", "gate", "control plane"),
    "execution_lab": ("sandbox", "lab runtime", "execute in lab", "runner"),
    "graph_runtime": ("graph", "scope", "trace", "repo graph", "topology", "subgraph"),
    "hardware_interface": ("hardware", "device", "driver"),
    "lab_benchmarks": ("lab", "benchmark", "terminal bench", "swe bench", "readiness", "fixture"),
    "llm_serving": ("llm", "model", "ollama", "serving", "generation"),
    "memory_knowledge": ("memory", "knowledge", "rag", "retrieval", "history", "navigation"),
    "observability_evals": ("eval", "test", "observability", "soak", "regression", "grading"),
    "office_assistant": ("office", "email", "meeting", "brief", "reply", "assistant"),
    "orchestrator_kernel": ("orchestrator", "runtime", "turn", "confirmation", "workflow", "kernel"),
    "research_self_evolution": ("research", "evolution", "self upgrade", "autonomy", "pulse"),
    "seaf_agents": ("scientist", "coder", "critic", "judge", "reviewer", "seaf"),
    "self_model": ("self model", "self profile", "inventory", "introspection", "jarvis itself"),
    "voice_pipeline": ("voice", "speech", "transcript", "tts", "stt"),
}
TEST_HINTS: dict[str, tuple[str, ...]] = {
    "apps_surface": ("runtime_api",),
    "browser_automation": ("browser", "desktop", "gui", "software_tools", "vision"),
    "channel_gateway": ("channel_gateway",),
    "cognition_router": ("intent_router", "router_model"),
    "connectors": ("connectors", "google_workspace"),
    "contracts_config": ("kernel_contracts", "module_manifest", "config"),
    "control_plane": ("control_plane", "promotion", "tool_adapter_registry"),
    "execution_lab": ("lab_runtime", "execution_module", "lab_resilience"),
    "graph_runtime": ("repo_graph", "execution_tracing"),
    "hardware_interface": ("hardware",),
    "lab_benchmarks": ("benchmark", "product_readiness", "software_interaction"),
    "llm_serving": ("llm_client",),
    "memory_knowledge": ("memory", "knowledge", "navigation"),
    "observability_evals": ("soak", "transcript", "readiness", "eval", "coverage"),
    "office_assistant": ("office",),
    "orchestrator_kernel": ("orchestrator", "kernel", "workflow", "task_lifecycle"),
    "research_self_evolution": ("research", "self_upgrade", "autonomy"),
    "seaf_agents": ("upgrade", "self_brain"),
    "self_model": ("self_model", "self_profile"),
    "voice_pipeline": ("voice",),
}


@dataclass(frozen=True)
class ScopeCandidate:
    module_id: str
    score: int
    reasons: tuple[str, ...] = ()


@dataclass
class ScopeResolver:
    root_dir: Path | None = None
    module_specs: tuple[ModuleSpec, ...] = DEFAULT_MODULE_SPECS

    def __post_init__(self) -> None:
        settings = get_settings()
        self.root_dir = Path(self.root_dir or settings.root_dir)
        self._specs_by_id = {spec.module_id: spec for spec in self.module_specs}

    def resolve_scope(
        self,
        *,
        task_text: str,
        current_file: str | None = None,
        mode: str | None = None,
        max_initial_files: int = 6,
        max_scope_expansion: int = 3,
    ) -> dict[str, Any]:
        normalized_task = self._normalize(task_text)
        normalized_mode = self._resolve_mode(normalized_task, mode)
        candidates = self._rank_candidates(normalized_task, current_file=current_file)
        target = candidates[0] if candidates else ScopeCandidate("orchestrator_kernel", 1, ("fallback",))
        related = self._related_modules(target.module_id, limit=max_scope_expansion)
        allowed_paths = self._module_paths([target.module_id, *related])
        representative_files = self._representative_files(target.module_id, max_files=max_initial_files)
        tests = self._tests_for_module(target.module_id)
        read_order = self._dedupe([*representative_files, *tests[: max(1, max_initial_files - len(representative_files))]])
        confidence = self._confidence(target.score)
        target_spec = self._specs_by_id.get(target.module_id)
        return {
            "mode": normalized_mode,
            "target_module": target.module_id,
            "target_label": target_spec.label if target_spec is not None else target.module_id,
            "confidence": confidence,
            "candidates": [
                {
                    "module_id": item.module_id,
                    "label": self._specs_by_id[item.module_id].label if item.module_id in self._specs_by_id else item.module_id,
                    "score": item.score,
                    "reasons": list(item.reasons),
                }
                for item in candidates[:5]
            ],
            "related_modules": related,
            "allowed_paths": allowed_paths,
            "read_order": read_order,
            "tests": tests,
            "avoid_paths": self._avoid_paths(),
            "budget": {
                "max_initial_files": max_initial_files,
                "max_scope_expansion": max_scope_expansion,
            },
            "graph_policy": {
                "must_use_graph_first": True,
                "expand_scope_only_with_reason": True,
                "file_reads_require_scope_evidence": True,
            },
        }

    def _rank_candidates(self, normalized_task: str, *, current_file: str | None) -> list[ScopeCandidate]:
        ranked: list[ScopeCandidate] = []
        current_path = self._normalize_path(current_file or "")
        for spec in self.module_specs:
            score = 0
            reasons: list[str] = []
            if spec.module_id.replace("_", " ") in normalized_task or spec.module_id in normalized_task:
                score += 6
                reasons.append("module_id_match")
            if self._normalize(spec.label) in normalized_task:
                score += 5
                reasons.append("label_match")
            for hint in MODULE_HINTS.get(spec.module_id, ()):
                if hint in normalized_task:
                    score += 3
                    reasons.append(f"hint:{hint}")
            for path in spec.paths:
                normalized_path = self._normalize_path(path)
                path_tail = normalized_path.rstrip("/").split("/")[-1]
                if current_path and (current_path == normalized_path or current_path.startswith(normalized_path.rstrip("/") + "/")):
                    score += 8
                    reasons.append(f"current_file:{path}")
                if path_tail and path_tail in normalized_task:
                    score += 2
                    reasons.append(f"path:{path_tail}")
            if score > 0:
                ranked.append(ScopeCandidate(spec.module_id, score, tuple(self._dedupe(reasons))))
        ranked.sort(key=lambda item: (-item.score, item.module_id))
        return ranked

    def _related_modules(self, module_id: str, *, limit: int) -> list[str]:
        related: list[str] = []
        for source, target, _relation in MODULE_RELATIONSHIPS:
            if source == module_id:
                related.append(target)
            elif target == module_id:
                related.append(source)
        return [item for item in self._dedupe(related) if item in self._specs_by_id][:limit]

    def _module_paths(self, module_ids: list[str]) -> list[str]:
        paths: list[str] = []
        for module_id in module_ids:
            spec = self._specs_by_id.get(module_id)
            if spec is None:
                continue
            for path in spec.paths:
                if (self.root_dir / path).exists():
                    paths.append(path.replace("\\", "/"))
        return self._dedupe(paths)

    def _representative_files(self, module_id: str, *, max_files: int) -> list[str]:
        spec = self._specs_by_id.get(module_id)
        if spec is None:
            return []
        files: list[str] = []
        for relative in spec.paths:
            resolved = self.root_dir / relative
            if not resolved.exists():
                continue
            if resolved.is_file():
                files.append(relative.replace("\\", "/"))
                continue
            preferred = [
                resolved / "__init__.py",
                resolved / "module.py",
                resolved / "kernel.py",
                resolved / "api.py",
                resolved / "README.md",
            ]
            for item in preferred:
                if item.exists() and item.is_file():
                    files.append(self._relative_path(item))
            for item in sorted(resolved.glob("*.py")):
                if item.name == "__init__.py":
                    continue
                files.append(self._relative_path(item))
        return self._dedupe(files)[:max_files]

    def _tests_for_module(self, module_id: str) -> list[str]:
        tests_dir = self.root_dir / "tests"
        if not tests_dir.exists():
            return []
        hints = TEST_HINTS.get(module_id, (module_id.replace("_", "-"), module_id))
        matched: list[str] = []
        for test_file in sorted(tests_dir.rglob("test_*.py")):
            name = test_file.name.lower()
            if any(hint.replace("-", "_").lower() in name for hint in hints):
                matched.append(self._relative_path(test_file))
        return matched

    def _avoid_paths(self) -> list[str]:
        return [
            ".git",
            ".pytest_cache",
            "__pycache__",
            "node_modules",
            "venv",
            "runtime/tmp",
            "pytest-cache-files-*",
        ]

    def _relative_path(self, path: Path) -> str:
        try:
            return path.relative_to(self.root_dir).as_posix()
        except ValueError:
            return path.as_posix()

    def _resolve_mode(self, normalized_task: str, mode: str | None) -> str:
        explicit = self._normalize(mode or "")
        if explicit in MODE_ALIASES:
            return MODE_ALIASES[explicit]
        for marker, resolved in MODE_ALIASES.items():
            if marker in normalized_task:
                return resolved
        return "module_fix"

    def _confidence(self, score: int) -> float:
        if score <= 0:
            return 0.2
        return round(min(0.95, 0.35 + score / 20), 2)

    def _normalize_path(self, value: str) -> str:
        return str(value or "").strip().replace("\\", "/").lstrip("./").lower()

    def _normalize(self, value: str) -> str:
        text = str(value or "").lower().strip()
        text = re.sub(r"[^a-z0-9_./:-]+", " ", text)
        return " ".join(text.split())

    def _dedupe(self, items: list[str]) -> list[str]:
        seen: set[str] = set()
        ordered: list[str] = []
        for item in items:
            value = str(item or "").strip()
            if not value or value in seen:
                continue
            if any(part in IGNORED_SCOPE_PARTS for part in Path(value).parts):
                continue
            ordered.append(value)
            seen.add(value)
        return ordered
