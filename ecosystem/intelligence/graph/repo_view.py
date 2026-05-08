from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ecosystem.channels import ChannelGatewayModule
from ecosystem.config import get_settings
from ecosystem.connectors import ConnectorsModule
from ecosystem.control_plane import ControlPlaneModule
from ecosystem.contracts import ModuleManifest
from ecosystem.evolution import ResearchSelfEvolutionModule
from ecosystem.execution import BrowserAutomationModule, ExecutionLabModule
from ecosystem.memory import MemoryKnowledgeModule
from ecosystem.office import OfficeAssistantModule


COUNTABLE_EXTENSIONS = {
    ".css",
    ".html",
    ".js",
    ".json",
    ".md",
    ".py",
    ".toml",
    ".yaml",
    ".yml",
}
IGNORED_PATH_PARTS = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    "venv",
}
DEFAULT_FOCUS_FLOW_ID = "office_assistant"


@dataclass(frozen=True)
class ModuleSpec:
    module_id: str
    label: str
    category: str
    status: str
    description: str
    paths: tuple[str, ...] = ()
    capability_seed: tuple[str, ...] = ()


@dataclass(frozen=True)
class FlowSpec:
    flow_id: str
    label: str
    status: str
    description: str
    module_ids: tuple[str, ...]


DEFAULT_MODULE_SPECS = (
    ModuleSpec(
        module_id="office_assistant",
        label="Office Assistant",
        category="product",
        status="active",
        description="Current product surface for office workflows over chat and voice.",
        paths=("ecosystem/office", "docs/modules/office-assistant"),
        capability_seed=(
            "office_assistant.email_triage",
            "office_assistant.draft_reply",
            "office_assistant.meeting_prep",
            "office_assistant.daily_brief",
        ),
    ),
    ModuleSpec(
        module_id="channel_gateway",
        label="Channel Gateway",
        category="channels",
        status="active",
        description="Telegram and future Zalo transport boundary.",
        paths=("ecosystem/channels", "docs/modules/channel-gateway"),
    ),
    ModuleSpec(
        module_id="orchestrator_kernel",
        label="Orchestrator Kernel",
        category="core",
        status="active",
        description="Turn routing, policy gate, workflow state, and runtime coordination.",
        paths=("ecosystem/runtime", "docs/modules/orchestrator-kernel"),
        capability_seed=(
            "orchestrator_kernel.turn_routing",
            "orchestrator_kernel.confirmation_gate",
            "orchestrator_kernel.workflow_state",
            "orchestrator_kernel.trace_handoff",
        ),
    ),
    ModuleSpec(
        module_id="memory_knowledge",
        label="Memory Knowledge",
        category="knowledge",
        status="active",
        description="History, retrieval, grounding, and navigation memory.",
        paths=("ecosystem/memory", "docs/modules/memory-knowledge"),
    ),
    ModuleSpec(
        module_id="connectors",
        label="Office Connectors",
        category="connectors",
        status="active",
        description="Google Workspace connectors and office system reads/writes.",
        paths=("ecosystem/connectors",),
    ),
    ModuleSpec(
        module_id="voice_pipeline",
        label="Voice Pipeline",
        category="voice",
        status="active",
        description="Speech-to-text, text-to-speech, and transcript persistence for note flows.",
        paths=("ecosystem/voice",),
        capability_seed=(
            "voice_pipeline.speech_to_text",
            "voice_pipeline.text_to_speech",
            "voice_pipeline.transcript_memory",
        ),
    ),
    ModuleSpec(
        module_id="graph_runtime",
        label="Graph Runtime",
        category="graph",
        status="support",
        description="Flow schema, trace monitor, and repo topology view support.",
        paths=("ecosystem/graph",),
        capability_seed=(
            "graph_runtime.flow_schema",
            "graph_runtime.trace_monitor",
            "graph_runtime.repo_view",
        ),
    ),
    ModuleSpec(
        module_id="observability_evals",
        label="Observability Evals",
        category="ops",
        status="support",
        description="Regression packs, benchmark runners, and trace-facing observability support.",
        paths=("ecosystem/observability", "ecosystem/evals", "docs/modules/observability-evals"),
        capability_seed=(
            "observability_evals.event_logs",
            "observability_evals.regression_pack",
            "observability_evals.benchmarks",
        ),
    ),
    ModuleSpec(
        module_id="control_plane",
        label="Control Plane",
        category="ops",
        status="support",
        description="Serving policy, governance, config, and self-model visibility.",
        paths=("ecosystem/control_plane", "ecosystem/registry"),
    ),
    ModuleSpec(
        module_id="browser_automation",
        label="Browser Automation",
        category="execution",
        status="support",
        description="Browser extension, debug bridge, and GUI broker integration.",
        paths=(
            "ecosystem/execution/browser_debug.py",
            "ecosystem/execution/browser_extension.py",
            "ecosystem/execution/browser_module.py",
            "ecosystem/execution/gui_broker.py",
            "browser_extension",
        ),
    ),
    ModuleSpec(
        module_id="execution_lab",
        label="Execution LAB",
        category="execution",
        status="deferred",
        description="LAB runtime and sandbox execution lane kept deferred in current roadmap.",
        paths=(
            "ecosystem/execution/lab_runtime.py",
            "ecosystem/execution/module.py",
            "ecosystem/execution/runner.py",
            "lab",
            "docs/deferred/lab-runtime",
        ),
    ),
    ModuleSpec(
        module_id="research_self_evolution",
        label="Research Self Evolution",
        category="research",
        status="deferred",
        description="Autonomy, research intake, and self-upgrade loop kept out of active priority.",
        paths=("ecosystem/evolution", "ecosystem/research", "ecosystem/self_upgrade"),
    ),
)

DEFAULT_FLOW_SPECS = (
    FlowSpec(
        flow_id="office_assistant",
        label="Office Assistant",
        status="active",
        description="Primary product loop for chat-based office work with approval-first actions.",
        module_ids=(
            "channel_gateway",
            "orchestrator_kernel",
            "memory_knowledge",
            "connectors",
            "office_assistant",
            "control_plane",
            "graph_runtime",
            "observability_evals",
        ),
    ),
    FlowSpec(
        flow_id="office_rag",
        label="Office RAG",
        status="active",
        description="Grounded retrieval loop for mail, files, calendar context, and action planning.",
        module_ids=(
            "channel_gateway",
            "orchestrator_kernel",
            "memory_knowledge",
            "connectors",
            "office_assistant",
            "observability_evals",
        ),
    ),
    FlowSpec(
        flow_id="telegram_channel",
        label="Telegram Channel",
        status="active",
        description="Current text-first delivery lane for the office assistant.",
        module_ids=(
            "channel_gateway",
            "orchestrator_kernel",
            "memory_knowledge",
            "office_assistant",
            "graph_runtime",
        ),
    ),
    FlowSpec(
        flow_id="voice_pipeline",
        label="Voice Pipeline",
        status="planned",
        description="Voice note intake, transcription, reply, and transcript memory handoff.",
        module_ids=(
            "channel_gateway",
            "voice_pipeline",
            "orchestrator_kernel",
            "memory_knowledge",
            "connectors",
            "office_assistant",
            "graph_runtime",
        ),
    ),
    FlowSpec(
        flow_id="zalo_channel",
        label="Zalo Channel",
        status="planned",
        description="Planned Zalo lane that should reuse the same contract as Telegram.",
        module_ids=(
            "channel_gateway",
            "orchestrator_kernel",
            "memory_knowledge",
            "office_assistant",
            "graph_runtime",
        ),
    ),
    FlowSpec(
        flow_id="browser_automation",
        label="Browser Automation",
        status="support",
        description="Interactive browser tooling and GUI broker lane that still supports the repo.",
        module_ids=(
            "browser_automation",
            "orchestrator_kernel",
            "control_plane",
            "graph_runtime",
            "observability_evals",
        ),
    ),
    FlowSpec(
        flow_id="autonomy_cycle",
        label="Autonomy Cycle",
        status="deferred",
        description="Research and self-evolution cycle kept out of the current product priority.",
        module_ids=(
            "control_plane",
            "research_self_evolution",
            "memory_knowledge",
            "graph_runtime",
            "observability_evals",
        ),
    ),
    FlowSpec(
        flow_id="lab_runtime",
        label="LAB Runtime",
        status="deferred",
        description="LAB sandbox and experiment flow kept frozen for now.",
        module_ids=(
            "execution_lab",
            "orchestrator_kernel",
            "control_plane",
            "graph_runtime",
            "observability_evals",
        ),
    ),
)

MODULE_RELATIONSHIPS = (
    ("channel_gateway", "orchestrator_kernel", "transport"),
    ("voice_pipeline", "channel_gateway", "voice_transport"),
    ("orchestrator_kernel", "memory_knowledge", "context"),
    ("orchestrator_kernel", "connectors", "tool_routing"),
    ("orchestrator_kernel", "control_plane", "policy"),
    ("orchestrator_kernel", "graph_runtime", "trace"),
    ("memory_knowledge", "connectors", "office_grounding"),
    ("office_assistant", "connectors", "office_actions"),
    ("office_assistant", "memory_knowledge", "grounded_answers"),
    ("graph_runtime", "observability_evals", "trace_review"),
    ("browser_automation", "control_plane", "ops_guard"),
    ("execution_lab", "control_plane", "ops_guard"),
    ("research_self_evolution", "control_plane", "governance"),
)


class RepoGraphView:
    def __init__(
        self,
        *,
        root_dir: Path | None = None,
        module_specs: tuple[ModuleSpec, ...] = DEFAULT_MODULE_SPECS,
        flow_specs: tuple[FlowSpec, ...] = DEFAULT_FLOW_SPECS,
        manifest_providers: dict[str, Callable[[], ModuleManifest]] | None = None,
    ) -> None:
        settings = get_settings()
        self.root_dir = Path(root_dir or settings.root_dir)
        self.module_specs = module_specs
        self.flow_specs = flow_specs
        self.manifest_providers = manifest_providers or self._default_manifest_providers()

    def build_payload(self) -> dict[str, Any]:
        module_flow_map = self._module_flow_map()
        nodes: list[dict[str, Any]] = []
        edge_index: dict[str, dict[str, Any]] = {}
        sequence_pairs: set[tuple[str, str]] = set()
        capability_count = 0
        default_focus_flow_id = next(
            (item.flow_id for item in self.flow_specs if item.flow_id == DEFAULT_FOCUS_FLOW_ID),
            self.flow_specs[0].flow_id if self.flow_specs else None,
        )

        for flow in self.flow_specs:
            flow_node_id = f"flow:{flow.flow_id}"
            nodes.append(
                {
                    "id": flow_node_id,
                    "entity_id": flow.flow_id,
                    "label": flow.label,
                    "node_type": "flow",
                    "category": "flow",
                    "status": flow.status,
                    "description": flow.description,
                    "flow_ids": [flow.flow_id],
                    "size": 44,
                    "module_ids": list(flow.module_ids),
                }
            )
            for module_id in flow.module_ids:
                self._merge_edge(
                    edge_index,
                    source=flow_node_id,
                    target=f"module:{module_id}",
                    edge_type="flow",
                    relation="contains",
                    flow_ids=[flow.flow_id],
                    weight=0.58,
                )
            for source_id, target_id in zip(flow.module_ids, flow.module_ids[1:]):
                source_node = f"module:{source_id}"
                target_node = f"module:{target_id}"
                sequence_pairs.add((source_node, target_node))
                self._merge_edge(
                    edge_index,
                    source=source_node,
                    target=target_node,
                    edge_type="sequence",
                    relation="sequence",
                    flow_ids=[flow.flow_id],
                    weight=0.88,
                )

        for spec in self.module_specs:
            file_count = self._count_files(spec.paths)
            paths = self._existing_paths(spec.paths)
            capability_names = self._capability_names(spec)
            flow_ids = module_flow_map.get(spec.module_id, [])
            nodes.append(
                {
                    "id": f"module:{spec.module_id}",
                    "entity_id": spec.module_id,
                    "label": spec.label,
                    "node_type": "module",
                    "category": spec.category,
                    "status": spec.status,
                    "description": spec.description,
                    "flow_ids": flow_ids,
                    "file_count": file_count,
                    "path_count": len(paths),
                    "paths": paths,
                    "capability_count": len(capability_names),
                    "size": min(56, 24 + len(capability_names) * 2 + min(file_count, 18)),
                }
            )
            for capability_name in capability_names:
                capability_count += 1
                capability_id = f"capability:{spec.module_id}:{self._slug(capability_name)}"
                nodes.append(
                    {
                        "id": capability_id,
                        "entity_id": capability_name,
                        "label": self._capability_label(capability_name),
                        "node_type": "capability",
                        "category": spec.category,
                        "status": spec.status,
                        "description": f"Capability under {spec.label}.",
                        "flow_ids": flow_ids,
                        "parent_module_id": spec.module_id,
                        "size": 12,
                    }
                )
                self._merge_edge(
                    edge_index,
                    source=f"module:{spec.module_id}",
                    target=capability_id,
                    edge_type="capability",
                    relation="capability",
                    flow_ids=flow_ids,
                    weight=0.42,
                )

        for source_id, target_id, relation in MODULE_RELATIONSHIPS:
            source_node = f"module:{source_id}"
            target_node = f"module:{target_id}"
            if (source_node, target_node) in sequence_pairs:
                continue
            shared_flows = sorted(set(module_flow_map.get(source_id, [])).union(module_flow_map.get(target_id, [])))
            self._merge_edge(
                edge_index,
                source=source_node,
                target=target_node,
                edge_type="dependency",
                relation=relation,
                flow_ids=shared_flows,
                weight=0.36,
            )

        modules = [
            {
                "id": spec.module_id,
                "label": spec.label,
                "category": spec.category,
                "status": spec.status,
                "description": spec.description,
                "flow_ids": module_flow_map.get(spec.module_id, []),
            }
            for spec in self.module_specs
        ]
        flows = [
            {
                "id": flow.flow_id,
                "label": flow.label,
                "status": flow.status,
                "description": flow.description,
                "module_ids": list(flow.module_ids),
            }
            for flow in self.flow_specs
        ]
        summary = {
            "flow_count": len(self.flow_specs),
            "module_count": len(self.module_specs),
            "capability_count": capability_count,
            "node_count": len(nodes),
            "edge_count": len(edge_index),
            "active_flow_count": sum(1 for item in self.flow_specs if item.status == "active"),
            "planned_flow_count": sum(1 for item in self.flow_specs if item.status == "planned"),
            "deferred_module_count": sum(1 for item in self.module_specs if item.status == "deferred"),
        }
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "default_focus_flow_id": default_focus_flow_id,
            "summary": summary,
            "flows": flows,
            "modules": modules,
            "nodes": nodes,
            "edges": list(edge_index.values()),
        }

    def _default_manifest_providers(self) -> dict[str, Callable[[], ModuleManifest]]:
        return {
            "office_assistant": lambda: OfficeAssistantModule().module_manifest(),
            "channel_gateway": lambda: ChannelGatewayModule().module_manifest(),
            "connectors": lambda: ConnectorsModule().module_manifest(),
            "memory_knowledge": lambda: MemoryKnowledgeModule().module_manifest(),
            "control_plane": lambda: ControlPlaneModule().module_manifest(),
            "browser_automation": lambda: BrowserAutomationModule().module_manifest(),
            "execution_lab": lambda: ExecutionLabModule().module_manifest(),
            "research_self_evolution": lambda: ResearchSelfEvolutionModule().module_manifest(),
        }

    def _module_flow_map(self) -> dict[str, list[str]]:
        mapping: dict[str, list[str]] = {spec.module_id: [] for spec in self.module_specs}
        for flow in self.flow_specs:
            for module_id in flow.module_ids:
                mapping.setdefault(module_id, [])
                if flow.flow_id not in mapping[module_id]:
                    mapping[module_id].append(flow.flow_id)
        return {key: sorted(value) for key, value in mapping.items()}

    def _capability_names(self, spec: ModuleSpec) -> list[str]:
        provider = self.manifest_providers.get(spec.module_id)
        names: list[str] = []
        if provider is not None:
            try:
                manifest = provider()
            except Exception:
                manifest = None
            if isinstance(manifest, ModuleManifest):
                names.extend(manifest.capability_names())
        for name in spec.capability_seed:
            if name not in names:
                names.append(name)
        return names

    def _existing_paths(self, relative_paths: tuple[str, ...]) -> list[str]:
        paths: list[str] = []
        for relative in relative_paths:
            resolved = self.root_dir / relative
            if resolved.exists():
                paths.append(relative.replace("\\", "/"))
        return paths

    def _count_files(self, relative_paths: tuple[str, ...]) -> int:
        total = 0
        for relative in relative_paths:
            resolved = self.root_dir / relative
            if not resolved.exists():
                continue
            if resolved.is_file():
                total += 1 if self._countable_file(resolved) else 0
                continue
            for path in resolved.rglob("*"):
                if not path.is_file():
                    continue
                if any(part in IGNORED_PATH_PARTS for part in path.parts):
                    continue
                if self._countable_file(path):
                    total += 1
        return total

    @staticmethod
    def _countable_file(path: Path) -> bool:
        return path.suffix.lower() in COUNTABLE_EXTENSIONS

    @staticmethod
    def _capability_label(name: str) -> str:
        tail = str(name or "").split(".")[-1].replace("_", " ").replace("-", " ").strip()
        if not tail:
            return "capability"
        return " ".join(part.capitalize() for part in tail.split())

    @staticmethod
    def _slug(value: str) -> str:
        text = str(value or "").strip().lower()
        chars = [char if char.isalnum() else "-" for char in text]
        slug = "".join(chars)
        while "--" in slug:
            slug = slug.replace("--", "-")
        return slug.strip("-") or "item"

    @staticmethod
    def _merge_edge(
        edge_index: dict[str, dict[str, Any]],
        *,
        source: str,
        target: str,
        edge_type: str,
        relation: str,
        flow_ids: list[str],
        weight: float,
    ) -> None:
        key = f"{source}|{target}|{edge_type}"
        current = edge_index.get(key)
        if current is None:
            edge_index[key] = {
                "id": key,
                "source": source,
                "target": target,
                "edge_type": edge_type,
                "relation": relation,
                "flow_ids": sorted(set(flow_ids)),
                "weight": weight,
            }
            return
        current["flow_ids"] = sorted(set(list(current.get("flow_ids") or []) + list(flow_ids or [])))
        current["weight"] = max(float(current.get("weight") or 0.0), float(weight))
