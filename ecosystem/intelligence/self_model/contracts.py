from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SymbolInventory:
    name: str
    kind: str
    lineno: int


@dataclass
class RouteInventory:
    path: str
    methods: list[str]
    handler: str
    lineno: int
    owner_path: str


@dataclass
class ModuleInventory:
    path: str
    module_id: str
    artifact_type: str
    live_lane: str
    verified_from: str
    imports: list[str] = field(default_factory=list)
    symbols: list[SymbolInventory] = field(default_factory=list)
    exported_names: list[str] = field(default_factory=list)
    routes: list[RouteInventory] = field(default_factory=list)
    parse_error: str | None = None


@dataclass
class ScriptInventory:
    path: str
    kind: str
    verified_from: str


@dataclass
class StaticPageInventory:
    path: str
    verified_from: str


@dataclass
class DocumentationInventory:
    path: str
    verified_from: str


@dataclass
class SelfModelInventorySnapshot:
    generated_at: str
    root_dir: str
    module_count: int
    route_count: int
    script_count: int
    static_page_count: int
    documentation_count: int
    modules: list[ModuleInventory]
    routes: list[RouteInventory]
    scripts: list[ScriptInventory]
    static_pages: list[StaticPageInventory]
    documentation: list[DocumentationInventory]
