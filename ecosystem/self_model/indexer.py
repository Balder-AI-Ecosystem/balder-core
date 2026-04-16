from __future__ import annotations

import ast
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.self_model.contracts import (
    DocumentationInventory,
    ModuleInventory,
    RouteInventory,
    ScriptInventory,
    SelfModelInventorySnapshot,
    StaticPageInventory,
    SymbolInventory,
)


HTTP_DECORATOR_MAP = {
    "get": ["GET"],
    "post": ["POST"],
    "put": ["PUT"],
    "patch": ["PATCH"],
    "delete": ["DELETE"],
    "websocket": ["WEBSOCKET"],
}


class SelfModelIndexer:
    def __init__(self, *, root_dir: Path | None = None, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.root_dir = root_dir or settings.root_dir
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "self_model_inventory.json"

    def build(self) -> SelfModelInventorySnapshot:
        modules = self._scan_modules()
        routes = [route for module in modules for route in module.routes]
        scripts = self._scan_scripts()
        static_pages = self._scan_static_pages()
        documentation = self._scan_documentation()
        return SelfModelInventorySnapshot(
            generated_at=datetime.now(timezone.utc).isoformat(),
            root_dir=str(self.root_dir),
            module_count=len(modules),
            route_count=len(routes),
            script_count=len(scripts),
            static_page_count=len(static_pages),
            documentation_count=len(documentation),
            modules=modules,
            routes=routes,
            scripts=scripts,
            static_pages=static_pages,
            documentation=documentation,
        )

    def write(self) -> tuple[SelfModelInventorySnapshot, str]:
        snapshot = self.build()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(asdict(snapshot), ensure_ascii=False, indent=2), encoding="utf-8")
        return snapshot, str(self.path)

    def _scan_modules(self) -> list[ModuleInventory]:
        modules: list[ModuleInventory] = []
        for relative in self._python_module_paths():
            modules.append(self._index_module(relative))
        return modules

    def _index_module(self, relative: Path) -> ModuleInventory:
        path = self.root_dir / relative
        source = path.read_text(encoding="utf-8", errors="replace")
        module = ModuleInventory(
            path=relative.as_posix(),
            module_id=self._module_id(relative),
            artifact_type="python_module",
            live_lane=self._lane_for_path(relative),
            verified_from="filesystem",
        )
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError as exc:
            module.parse_error = f"{exc.msg} @ line {exc.lineno}"
            return module

        module.imports = self._extract_imports(tree)
        module.symbols = self._extract_symbols(tree)
        module.exported_names = self._extract_exports(tree)
        module.routes = self._extract_routes(tree, owner_path=relative.as_posix())
        return module

    def _extract_imports(self, tree: ast.AST) -> list[str]:
        imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.add(alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.add(node.module)
        return sorted(imports)

    def _extract_symbols(self, tree: ast.Module) -> list[SymbolInventory]:
        items: list[SymbolInventory] = []
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                items.append(SymbolInventory(name=node.name, kind="class", lineno=int(node.lineno)))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                items.append(
                    SymbolInventory(
                        name=node.name,
                        kind="async_function" if isinstance(node, ast.AsyncFunctionDef) else "function",
                        lineno=int(node.lineno),
                    )
                )
        return items

    def _extract_exports(self, tree: ast.Module) -> list[str]:
        exports: list[str] = []
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    value = self._literal_strings(node.value)
                    if value:
                        exports.extend(value)
        return sorted(set(exports))

    def _literal_strings(self, node: ast.AST) -> list[str]:
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            values: list[str] = []
            for item in node.elts:
                if isinstance(item, ast.Constant) and isinstance(item.value, str):
                    values.append(item.value)
            return values
        return []

    def _extract_routes(self, tree: ast.Module, *, owner_path: str) -> list[RouteInventory]:
        routes: list[RouteInventory] = []
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                payload = self._route_from_decorator(decorator, handler=node.name, lineno=int(node.lineno), owner_path=owner_path)
                if payload is not None:
                    routes.append(payload)
        return routes

    def _route_from_decorator(
        self,
        decorator: ast.AST,
        *,
        handler: str,
        lineno: int,
        owner_path: str,
    ) -> RouteInventory | None:
        if not isinstance(decorator, ast.Call):
            return None
        if not isinstance(decorator.func, ast.Attribute):
            return None
        if not isinstance(decorator.func.value, ast.Name):
            return None
        decorator_name = str(decorator.func.attr or "").lower()
        if decorator.func.value.id not in {"app", "router"}:
            return None
        methods = HTTP_DECORATOR_MAP.get(decorator_name)
        if methods is None:
            return None
        if not decorator.args:
            return None
        first_arg = decorator.args[0]
        if not isinstance(first_arg, ast.Constant) or not isinstance(first_arg.value, str):
            return None
        return RouteInventory(
            path=first_arg.value,
            methods=list(methods),
            handler=handler,
            lineno=lineno,
            owner_path=owner_path,
        )

    def _python_module_paths(self) -> list[Path]:
        candidates: list[Path] = []
        roots = [Path("main.py"), Path("apps"), Path("ecosystem"), Path("tests")]
        for root in roots:
            absolute = self.root_dir / root
            if absolute.is_file():
                candidates.append(root)
                continue
            if not absolute.exists():
                continue
            for path in absolute.rglob("*.py"):
                if "__pycache__" in path.parts:
                    continue
                candidates.append(path.relative_to(self.root_dir))
        candidates.sort()
        return candidates

    def _scan_scripts(self) -> list[ScriptInventory]:
        scripts_dir = self.root_dir / "scripts"
        if not scripts_dir.exists():
            return []
        items: list[ScriptInventory] = []
        for path in sorted(scripts_dir.iterdir()):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix not in {".ps1", ".py"}:
                continue
            items.append(
                ScriptInventory(
                    path=path.relative_to(self.root_dir).as_posix(),
                    kind="powershell_script" if suffix == ".ps1" else "python_script",
                    verified_from="filesystem",
                )
            )
        return items

    def _scan_static_pages(self) -> list[StaticPageInventory]:
        # Static UI surfaces are not treated as runtime artifacts.
        return []

    def _scan_documentation(self) -> list[DocumentationInventory]:
        candidates: list[Path] = []
        root_readme = self.root_dir / "README.md"
        if root_readme.exists():
            candidates.append(root_readme)
        docs_dir = self.root_dir / "docs"
        if docs_dir.exists():
            candidates.extend(sorted(path for path in docs_dir.rglob("*.md") if path.is_file()))
        return [
            DocumentationInventory(
                path=path.relative_to(self.root_dir).as_posix(),
                verified_from="filesystem",
            )
            for path in candidates
        ]

    def _module_id(self, relative: Path) -> str:
        if relative.name == "main.py":
            return "main"
        parts = list(relative.with_suffix("").parts)
        return ".".join(parts)

    def _lane_for_path(self, relative: Path) -> str:
        path = relative.as_posix()
        if path == "main.py" or path.startswith("apps/"):
            return "entry"
        if path.startswith("ecosystem/observability/"):
            return "observability"
        if path.startswith("ecosystem/seaf/") or path.startswith("ecosystem/execution/"):
            return "lab"
        if path.startswith("ecosystem/research/") or path.startswith("ecosystem/self_upgrade/"):
            return "autonomy"
        if path.startswith("ecosystem/runtime/orchestrator.py"):
            return "core"
        if path.startswith("ecosystem/runtime/"):
            return "runtime"
        if path.startswith("ecosystem/cognition/") or path.startswith("ecosystem/llm/"):
            return "core"
        if path.startswith("ecosystem/memory/strategy.py"):
            return "lab"
        if path.startswith("ecosystem/memory/"):
            return "core"
        if path.startswith("tests/"):
            return "evaluation"
        return "system"
