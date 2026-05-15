from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


IMPLEMENTATION_HINTS = (
    "nam o dau",
    "o dau",
    "xu ly",
    "xu ly the nao",
    "handler",
    "owner_path",
    "line number",
    "symbols",
    "file",
    "module",
    "source",
    "source code",
    "code",
    "class",
    "function",
    "script",
    "route",
    "router",
    "endpoint",
    ".py",
    ".ps1",
    ".html",
)
DOCUMENTATION_HINTS = (
    "read",
    "doc",
    "docs",
    "documentation",
    "readme",
    "architecture.md",
    "md",
    "tai lieu",
    "doc nay",
    "ban architecture",
    "danh gia",
    "tom tat",
)
RUNTIME_STATE_HINTS = (
    "status",
    "state",
    "running",
    "healthy",
    "degraded",
    "watchdog",
    "preflight",
    "scheduler",
    "service",
    "runtime",
    "lab",
    "policy",
    "json",
)
TOPOLOGY_HINTS = (
    "gom nhung gi",
    "memory",
    "nhin duoc",
    "nhin thay",
    "thay duoc",
    "he thong cua minh",
    "he thong cua ban",
    "architecture",
    "structure",
    "topology",
    "graph",
    "relationship",
    "dependency",
    "flow",
    "lane",
    "kien truc",
    "cau truc",
    "quan he",
    "phu thuoc",
    "noi voi",
)
SELF_VISIBILITY_HINTS = (
    "nhin duoc he thong",
    "nhin thay he thong",
    "thay duoc he thong",
    "co nhin duoc",
    "co thay duoc",
    "he thong cua minh",
    "he thong cua ban",
    "nhin duoc code",
    "nhin duoc runtime",
    "nhin duoc repo",
    "graph trace",
    "trace id",
    "runtime graph",
    "repo graph",
    "self model graph",
)
INCIDENT_HINTS = (
    "loi cuoi cung",
    "cuoi cung",
    "error",
    "fail",
    "failure registry",
    "failure_registry",
    "incident",
    "trace",
    "replay",
    "compare",
    "dependency",
    "node",
    "root cause",
    "nguyen nhan",
    "loi",
    "chan doan",
    "dinh tuyen sai",
    "blocked",
    "crash",
)
SELF_HINTS = (
    "jarvis",
    "javis",
    "orchestrator",
    "memory",
    "repo",
    "runtime",
    "watchdog",
    "preflight",
    "autonomy",
    "soak",
    "canary",
    "graph",
    "trace",
    "self model",
    "chinh no",
    "he thong",
)
EXTERNAL_BENCHMARK_MARKERS = (
    "benchmark_mode: external_repo_task",
    "standard benchmark",
    "swe-bench",
    "swe bench",
    "terminal-bench",
    "terminal bench",
    "gaia benchmark",
)
LOCAL_PATH_PREFIXES = (
    "apps/",
    "config/",
    "docs/",
    "ecosystem/",
    "runtime/",
    "scripts/",
    "static/",
    "tests/",
)
FILENAME_RE = re.compile(r"[\w./-]+\.(?:py|json|ps1|html|md)", re.IGNORECASE)
ROUTE_RE = re.compile(r"/[A-Za-z0-9._/-]+")
EXTERNAL_REPO_RE = re.compile(r"\b(?:repo|repository):\s*(?!jarvis\b|javis\b)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.IGNORECASE)
EXTERNAL_REPO_CONTEXT_RE = re.compile(
    r"\b(?:upstream|external|target|third\s+party|another|other)\s+(?:repo|repository)\b",
    re.IGNORECASE,
)
SELF_REPO_CONTEXT_RE = re.compile(
    r"\b(?:repo|repository)\s+(?:nay|hien\s+tai|local|jarvis|javis)\b|"
    r"\b(?:jarvis|javis)\s+(?:repo|repository)\b",
    re.IGNORECASE,
)


@dataclass
class SelfQueryDecision:
    activated: bool
    query_type: str
    claim_label: str
    confidence: float
    source_labels: list[str] = field(default_factory=list)
    matched_items: list[str] = field(default_factory=list)
    facts: list[dict[str, Any]] = field(default_factory=list)
    context: str = ""


class SelfQueryRouter:
    def __init__(self, *, root_dir: Path | None = None, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.root_dir = Path(root_dir or settings.root_dir)
        self.state_dir = Path(state_dir or settings.state_dir)
        self.inventory_path = self.state_dir / "self_model_inventory.json"
        self.route_index_path = self.state_dir / "self_model_routes.json"
        self.state_schema_path = self.state_dir / "self_model_state_schema.json"
        self.graph_incidents_path = self.state_dir / "graph_incidents.json"
        self.latest_trace_replay_path = self.state_dir / "latest_trace_replay.json"
        self.latest_trace_compare_path = self.state_dir / "latest_trace_compare.json"

    def route(self, query: str) -> SelfQueryDecision:
        normalized = _normalize(query)
        if _looks_like_external_benchmark_task(query, normalized):
            return SelfQueryDecision(
                activated=False,
                query_type="external_repo_task",
                claim_label="external_task_not_self_model",
                confidence=0.0,
            )
        query_type = self._classify_query(query, normalized)
        if query_type is None:
            return SelfQueryDecision(
                activated=False,
                query_type="non_self_query",
                claim_label="unknown_needs_inspection",
                confidence=0.0,
            )
        if query_type == "implementation_query":
            return self._build_implementation_decision(query, normalized)
        if query_type == "documentation_query":
            return self._build_documentation_decision(query, normalized)
        if query_type == "runtime_state_query":
            return self._build_runtime_state_decision(query, normalized)
        if query_type == "incident_query":
            return self._build_incident_decision(normalized)
        return self._build_topology_decision(normalized)

    def _classify_query(self, query: str, normalized: str) -> str | None:
        file_hits = FILENAME_RE.findall(query)
        route_hits = _route_hits_excluding_file_paths(query, file_hits)
        has_strong_self_signal = _has_strong_self_signal(normalized)
        forced_incident_query = _should_force_incident_query(normalized)
        if has_strong_self_signal and _contains_any(normalized, SELF_VISIBILITY_HINTS):
            return "topology_query"
        if forced_incident_query:
            return "incident_query"
        local_file_hits = [item for item in file_hits if _looks_like_local_path(item)]
        route_query_hint = _contains_any(normalized, ("route", "router", "endpoint", "/api")) or any(
            token in _tokenize(normalized) for token in {"route", "router", "endpoint", "api"}
        )
        scores = {
            "implementation_query": _score_hint_matches(normalized, IMPLEMENTATION_HINTS),
            "documentation_query": _score_hint_matches(normalized, DOCUMENTATION_HINTS),
            "runtime_state_query": _score_hint_matches(normalized, RUNTIME_STATE_HINTS),
            "topology_query": _score_hint_matches(normalized, TOPOLOGY_HINTS),
            "incident_query": _score_hint_matches(normalized, INCIDENT_HINTS),
        }
        md_file_hits = [item for item in file_hits if str(item).lower().endswith(".md")]
        code_file_hits = [item for item in file_hits if not str(item).lower().endswith(".md")]
        if (route_hits and (has_strong_self_signal or route_query_hint)) or code_file_hits:
            scores["implementation_query"] += 5
        if md_file_hits:
            scores["documentation_query"] += 6
        if has_strong_self_signal:
            scores["runtime_state_query"] += 1
            scores["topology_query"] += 1
            scores["incident_query"] += 1
            scores["documentation_query"] += 1
        if not forced_incident_query:
            scores["incident_query"] = 0
        best = max(scores, key=scores.get)
        if scores[best] <= 0:
            return None
        if file_hits and not has_strong_self_signal and not local_file_hits:
            return None
        if route_hits and not has_strong_self_signal and not route_query_hint:
            return None
        if not has_strong_self_signal and not route_hits and not file_hits and scores[best] < 2:
            return None
        if best == "implementation_query" and not _should_allow_implementation_query(
            normalized=normalized,
            route_hits=route_hits,
            local_file_hits=local_file_hits,
            code_file_hits=code_file_hits,
        ):
            return None
        if md_file_hits and not route_hits and not code_file_hits:
            return "documentation_query"
        if route_hits or local_file_hits or (file_hits and has_strong_self_signal):
            return "implementation_query"
        return best

    def _build_implementation_decision(self, query: str, normalized: str) -> SelfQueryDecision:
        inventory = self._load_json(self.inventory_path)
        route_index = self._load_json(self.route_index_path)
        query_tokens = _tokenize(normalized)
        file_hints = [item.lower().replace("\\", "/") for item in FILENAME_RE.findall(query)]
        route_hints = [
            item.strip().lower()
            for item in _route_hits_excluding_file_paths(query, file_hints)
        ]

        modules = inventory.get("modules", [])
        routes = route_index.get("items") or inventory.get("routes", [])
        scripts = inventory.get("scripts", [])
        static_pages = inventory.get("static_pages", [])

        matched_routes = self._top_matches(routes, lambda item: self._score_route(item, normalized, query_tokens, route_hints), limit=3)
        matched_modules = self._top_matches(modules, lambda item: self._score_module(item, normalized, query_tokens, file_hints), limit=3)
        matched_scripts = self._top_matches(scripts, lambda item: self._score_path_item(item, normalized, file_hints), limit=2)
        matched_pages = self._top_matches(static_pages, lambda item: self._score_path_item(item, normalized, file_hints), limit=2)

        blocks = [
            "\n".join(
                [
                    "[SELF_MODEL_ROUTING]",
                    "query_type=implementation_query",
                    "claim_label=verified_from_code",
                    "prefer_truth_source=filesystem_source_code",
                ]
            )
        ]
        matched_items: list[str] = []
        facts: list[dict[str, Any]] = []
        for route in matched_routes:
            matched_items.append(str(route.get("path") or ""))
            facts.append(
                {
                    "artifact": "route",
                    "path": route.get("path"),
                    "methods": list(route.get("methods", [])),
                    "handler": route.get("handler"),
                    "owner_path": route.get("owner_path"),
                    "line": route.get("lineno"),
                }
            )
            blocks.append(self._format_route_block(route))
        for module in matched_modules:
            matched_items.append(str(module.get("path") or ""))
            facts.append(
                {
                    "artifact": "python_module",
                    "path": module.get("path"),
                    "module_id": module.get("module_id"),
                    "live_lane": module.get("live_lane"),
                    "imports": list(module.get("imports", [])),
                    "symbols": list(module.get("symbols", [])),
                }
            )
            blocks.append(self._format_module_block(module))
        for script in matched_scripts:
            matched_items.append(str(script.get("path") or ""))
            facts.append({"artifact": "script", "path": script.get("path")})
            blocks.append(self._format_path_block(script, artifact="script"))
        for page in matched_pages:
            matched_items.append(str(page.get("path") or ""))
            facts.append({"artifact": "static_page", "path": page.get("path")})
            blocks.append(self._format_path_block(page, artifact="static_page"))

        if len(blocks) == 1:
            blocks.append(
                "\n".join(
                    [
                        "[UNKNOWN_NEEDS_INSPECTION]",
                        "detail=No direct implementation match was found in the current filesystem-verified inventory snapshot.",
                        f"inventory_path={self.inventory_path}",
                    ]
                )
            )
            claim_label = "unknown_needs_inspection"
            confidence = 0.42
        else:
            claim_label = "verified_from_code"
            confidence = min(0.98, 0.6 + 0.08 * len(matched_items))

        return SelfQueryDecision(
            activated=True,
            query_type="implementation_query",
            claim_label=claim_label,
            confidence=confidence,
            source_labels=["verified_from_code"],
            matched_items=matched_items,
            facts=facts,
            context="\n\n".join(blocks),
        )

    def _build_runtime_state_decision(self, query: str, normalized: str) -> SelfQueryDecision:
        schema = self._load_json(self.state_schema_path)
        query_tokens = _tokenize(normalized)
        items = schema.get("items", [])
        matched_items = self._top_matches(items, lambda item: self._score_state_item(item, normalized, query_tokens), limit=3)

        blocks = [
            "\n".join(
                [
                    "[SELF_MODEL_ROUTING]",
                    "query_type=runtime_state_query",
                    "claim_label=verified_from_runtime_state",
                    "prefer_truth_source=runtime_state",
                ]
            )
        ]
        matched_names: list[str] = []
        facts: list[dict[str, Any]] = []
        for item in matched_items:
            matched_names.append(str(item.get("name") or ""))
            facts.append(
                {
                    "artifact": "state",
                    "file": item.get("name"),
                    "path": str(self._resolve_state_path(item)),
                    "selected_values": self._summarize_state_payload(self._load_json(self._resolve_state_path(item)), query_tokens),
                    "available_keys": list(item.get("top_level_keys", [])),
                }
            )
            blocks.append(self._format_state_block(item, query_tokens))

        if len(blocks) == 1:
            blocks.append(
                "\n".join(
                    [
                        "[UNKNOWN_NEEDS_INSPECTION]",
                        "detail=No direct runtime state file matched the query in the current schema manifest.",
                        f"state_schema_path={self.state_schema_path}",
                    ]
                )
            )
            claim_label = "unknown_needs_inspection"
            confidence = 0.4
        else:
            claim_label = "verified_from_runtime_state"
            confidence = min(0.98, 0.64 + 0.1 * len(matched_names))

        return SelfQueryDecision(
            activated=True,
            query_type="runtime_state_query",
            claim_label=claim_label,
            confidence=confidence,
            source_labels=["verified_from_runtime_state"],
            matched_items=matched_names,
            facts=facts,
            context="\n\n".join(blocks),
        )

    def _build_documentation_decision(self, query: str, normalized: str) -> SelfQueryDecision:
        inventory = self._load_json(self.inventory_path)
        query_tokens = _tokenize(normalized)
        file_hints = [item.lower().replace("\\", "/") for item in FILENAME_RE.findall(query)]
        docs = inventory.get("documentation", [])
        matched_docs = self._top_matches(docs, lambda item: self._score_path_item(item, normalized, file_hints), limit=3)

        blocks = [
            "\n".join(
                [
                    "[SELF_MODEL_ROUTING]",
                    "query_type=documentation_query",
                    "claim_label=verified_from_code",
                    "prefer_truth_source=local_documentation",
                ]
            )
        ]
        matched_items: list[str] = []
        facts: list[dict[str, Any]] = []
        for doc in matched_docs:
            path = str(doc.get("path") or "")
            matched_items.append(path)
            resolved = self.root_dir / Path(path)
            excerpt = self._read_excerpt(resolved)
            facts.append(
                {
                    "artifact": "documentation",
                    "path": path,
                    "excerpt": excerpt,
                }
            )
            blocks.append(self._format_path_block(doc, artifact="documentation"))
            if excerpt:
                blocks.append("\n".join(["[DOCUMENT_EXCERPT]", excerpt]))

        if len(blocks) == 1:
            blocks.append(
                "\n".join(
                    [
                        "[UNKNOWN_NEEDS_INSPECTION]",
                        "detail=No local documentation file matched the query in the current inventory snapshot.",
                        f"inventory_path={self.inventory_path}",
                    ]
                )
            )
            claim_label = "unknown_needs_inspection"
            confidence = 0.4
        else:
            claim_label = "verified_from_code"
            confidence = min(0.96, 0.62 + 0.08 * len(matched_items))

        return SelfQueryDecision(
            activated=True,
            query_type="documentation_query",
            claim_label=claim_label,
            confidence=confidence,
            source_labels=["verified_from_code"],
            matched_items=matched_items,
            facts=facts,
            context="\n\n".join(blocks),
        )

    def _build_topology_decision(self, normalized: str) -> SelfQueryDecision:
        inventory = self._load_json(self.inventory_path)
        query_tokens = _tokenize(normalized)
        modules = inventory.get("modules", [])
        matched_modules = self._top_matches(modules, lambda item: self._score_module(item, normalized, query_tokens, []), limit=3)
        lane_counts = self._lane_counts(modules)

        blocks = [
            "\n".join(
                [
                    "[SELF_MODEL_ROUTING]",
                    "query_type=topology_query",
                    "claim_label=inferred_from_graph_or_trace",
                    "prefer_truth_source=graph_context_then_inventory",
                ]
            ),
            "\n".join(
                [
                    "[INFERRED_FROM_GRAPH_OR_TRACE]",
                    "detail=Use GRAPH_CONTEXT for cross-module relationships and flow sequencing. Use verified_from_code blocks below only for filesystem-confirmed ownership and lane placement.",
                ]
            ),
        ]
        matched_items: list[str] = []
        facts: list[dict[str, Any]] = []
        if _contains_any(normalized, SELF_VISIBILITY_HINTS):
            facts.append(
                {
                    "artifact": "self_visibility",
                    "inventory_path": str(self.inventory_path),
                    "route_index_path": str(self.route_index_path),
                    "state_schema_path": str(self.state_schema_path),
                    "incident_store_path": str(self.graph_incidents_path),
                    "trace_replay_path": str(self.latest_trace_replay_path),
                    "capabilities": [
                        "repo/module/route inventory",
                        "runtime state schema and selected JSON state",
                        "repo topology through graph_runtime and self_model",
                        "trace replay and incident artifacts by trace_id when available",
                    ],
                    "limits": [
                        "not direct omniscient OS, hardware, camera, or private-file access",
                        "personal files and OS processes require configured tools and allowed paths",
                    ],
                }
            )
            blocks.append(
                "\n".join(
                    [
                        "[INFERRED_FROM_GRAPH_OR_TRACE]",
                        "artifact=self_visibility",
                        f"inventory_path={self.inventory_path}",
                        f"route_index_path={self.route_index_path}",
                        f"state_schema_path={self.state_schema_path}",
                        f"incident_store_path={self.graph_incidents_path}",
                        f"trace_replay_path={self.latest_trace_replay_path}",
                        "detail=JARVIS can answer bounded self-visibility questions from self-model inventory, repo graph/topology, runtime state schema, and trace/incident artifacts.",
                    ]
                )
            )
        if lane_counts:
            lane_summary = ", ".join(f"{lane}={count}" for lane, count in sorted(lane_counts.items()))
            facts.append({"artifact": "lane_summary", "items": dict(sorted(lane_counts.items()))})
            blocks.append("\n".join(["[VERIFIED_FROM_CODE]", "artifact=lane_summary", f"items={lane_summary}"]))
        for module in matched_modules:
            matched_items.append(str(module.get("path") or ""))
            facts.append(
                {
                    "artifact": "python_module",
                    "path": module.get("path"),
                    "module_id": module.get("module_id"),
                    "live_lane": module.get("live_lane"),
                    "imports": list(module.get("imports", [])),
                    "symbols": list(module.get("symbols", [])),
                }
            )
            blocks.append(self._format_module_block(module))

        return SelfQueryDecision(
            activated=True,
            query_type="topology_query",
            claim_label="inferred_from_graph_or_trace",
            confidence=0.72 if matched_items or lane_counts else 0.45,
            source_labels=["inferred_from_graph_or_trace", "verified_from_code"],
            matched_items=matched_items,
            facts=facts,
            context="\n\n".join(blocks),
        )

    def _build_incident_decision(self, normalized: str) -> SelfQueryDecision:
        query_tokens = _tokenize(normalized)
        incidents = self._load_json(self.graph_incidents_path)
        replay = self._load_json(self.latest_trace_replay_path)
        compare = self._load_json(self.latest_trace_compare_path)

        blocks = [
            "\n".join(
                [
                    "[SELF_MODEL_ROUTING]",
                    "query_type=incident_query",
                    "claim_label=inferred_from_graph_or_trace",
                    "prefer_truth_source=execution_traces_then_incident_store",
                ]
            )
        ]
        matched_items: list[str] = []
        facts: list[dict[str, Any]] = []
        latest_incident = self._best_incident_item(incidents.get("items", []), query_tokens)
        if latest_incident:
            matched_items.append(str(latest_incident.get("trace_id") or "latest_incident"))
            root_cause = latest_incident.get("root_cause", {}) or {}
            facts.append(
                {
                    "artifact": "graph_incident",
                    "trace_id": latest_incident.get("trace_id"),
                    "flow_id": latest_incident.get("flow_id"),
                    "status": latest_incident.get("status"),
                    "root_node": root_cause.get("node_id"),
                    "suspected_dependency": root_cause.get("suspected_dependency"),
                    "root_message": root_cause.get("error_message") or latest_incident.get("last_message"),
                }
            )
            blocks.append(self._format_incident_block(latest_incident))
        if replay:
            matched_items.append(str(replay.get("trace_id") or "trace_replay"))
            replay_root = replay.get("root_cause", {}) or {}
            facts.append(
                {
                    "artifact": "trace_replay",
                    "trace_id": replay.get("trace_id"),
                    "flow_id": replay.get("flow_id"),
                    "trace_status": replay.get("trace_status"),
                    "root_node": replay_root.get("node_id"),
                    "suspected_dependency": replay_root.get("suspected_dependency"),
                    "root_message": replay_root.get("error_message"),
                }
            )
            blocks.append(self._format_trace_replay_block(replay))
        if compare:
            matched_items.append(str(compare.get("after_trace_id") or compare.get("before_trace_id") or "trace_compare"))
            facts.append(
                {
                    "artifact": "trace_compare",
                    "before_trace_id": compare.get("before_trace_id"),
                    "after_trace_id": compare.get("after_trace_id"),
                    "resolved": compare.get("resolved"),
                    "status_changed": compare.get("status_changed"),
                    "remaining_failed_nodes": list(compare.get("remaining_failed_nodes", [])),
                }
            )
            blocks.append(self._format_trace_compare_block(compare))
        runtime_state_item = self._incident_runtime_state_block(query_tokens)
        if runtime_state_item:
            blocks.append(runtime_state_item)

        if len(blocks) == 1:
            blocks.append(
                "\n".join(
                    [
                        "[UNKNOWN_NEEDS_INSPECTION]",
                        "detail=No incident or trace artifact is available yet in the current runtime state.",
                    ]
                )
            )
            confidence = 0.38
        else:
            confidence = min(0.96, 0.68 + 0.06 * len(matched_items))

        return SelfQueryDecision(
            activated=True,
            query_type="incident_query",
            claim_label="inferred_from_graph_or_trace",
            confidence=confidence,
            source_labels=["inferred_from_graph_or_trace", "verified_from_runtime_state"],
            matched_items=matched_items,
            facts=facts,
            context="\n\n".join(blocks),
        )

    def _incident_runtime_state_block(self, query_tokens: set[str]) -> str:
        schema = self._load_json(self.state_schema_path)
        items = schema.get("items", [])
        preferred_names = {"runtime_watchdog_status.json", "runtime_service_recovery.json", "autonomy_run_status.json"}
        candidates = [item for item in items if str(item.get("name") or "") in preferred_names]
        if not candidates:
            return ""
        normalized = " ".join(sorted(query_tokens))
        best = self._top_matches(candidates, lambda item: self._score_state_item(item, normalized, query_tokens), limit=1)
        if not best:
            return ""
        return self._format_state_block(best[0], query_tokens)

    def _best_incident_item(self, items: list[dict[str, Any]], query_tokens: set[str]) -> dict[str, Any] | None:
        scored = self._top_matches(items, lambda item: self._score_incident_item(item, query_tokens), limit=1)
        return scored[0] if scored else None

    def _score_route(
        self,
        item: dict[str, Any],
        normalized: str,
        query_tokens: set[str],
        route_hints: list[str],
    ) -> int:
        path = str(item.get("path") or "").lower()
        handler = _normalize(str(item.get("handler") or ""))
        owner_path = str(item.get("owner_path") or "").lower().replace("\\", "/")
        basename = Path(owner_path).name
        score = 0
        if path and path != "/" and path in normalized:
            score += 12
        if path == "/" and path in route_hints:
            score += 12
        if path and path in route_hints:
            score += 14
        if handler and handler in query_tokens:
            score += 3
        if basename and basename in normalized:
            score += 3
        if score > 0 and (
            "route" in normalized or "router" in normalized or "endpoint" in normalized or "api" in query_tokens
        ):
            score += 1
        return score

    def _score_module(
        self,
        item: dict[str, Any],
        normalized: str,
        query_tokens: set[str],
        file_hints: list[str],
    ) -> int:
        path = str(item.get("path") or "").lower().replace("\\", "/")
        basename = Path(path).name
        stem = Path(path).stem
        module_id = _normalize(str(item.get("module_id") or "")).replace(".", " ")
        score = 0
        if path and path in normalized:
            score += 12
        if basename and basename in normalized:
            score += 10
        if stem and stem in query_tokens:
            score += 4
        if module_id and module_id in normalized:
            score += 6
        if ("intentrouter" in normalized or "intent router" in normalized) and path == "ecosystem/kernel/intent/routing.py":
            score += 20
        if "intent router" in normalized and path == "ecosystem/config/settings.py":
            score += 6
        if ("file cau hinh router" in normalized or "config router" in normalized) and path in {
            "ecosystem/kernel/constants.py",
            "ecosystem/config/settings.py",
        }:
            score += 10
        artifact_tokens = _artifact_tokens(" ".join([path, module_id]))
        overlap = artifact_tokens.intersection(query_tokens)
        if overlap:
            score += min(6, len(overlap) * 2)
        if "memory" in query_tokens and path.startswith("ecosystem/domains/memory/"):
            score += 6
        if any(hint == basename or hint.endswith("/" + basename) or hint == path for hint in file_hints):
            score += 12
        for symbol in item.get("symbols", [])[:40]:
            name = _normalize(str(symbol.get("name") or ""))
            if name and name in query_tokens:
                score += 2
        lane = _normalize(str(item.get("live_lane") or ""))
        if lane and lane in query_tokens:
            score += 1
        return score

    def _score_path_item(self, item: dict[str, Any], normalized: str, file_hints: list[str]) -> int:
        path = str(item.get("path") or "").lower().replace("\\", "/")
        basename = Path(path).name
        score = 0
        if path and path in normalized:
            score += 10
        if basename and basename in normalized:
            score += 8
        if any(hint == basename or hint.endswith("/" + basename) or hint == path for hint in file_hints):
            score += 10
        return score

    def _score_state_item(self, item: dict[str, Any], normalized: str, query_tokens: set[str]) -> int:
        name = str(item.get("name") or "").lower()
        stem = Path(name).stem
        top_level_keys = item.get("top_level_keys", [])
        score = 0
        if name and name in normalized:
            score += 12
        if stem and stem in normalized:
            score += 10
        for token in _artifact_tokens(stem):
            if token in query_tokens:
                score += 2
        for key in top_level_keys[:40]:
            key_tokens = _artifact_tokens(str(key))
            if any(token in query_tokens for token in key_tokens):
                score += 1
        if "status" in query_tokens and any(str(key).lower() == "status" for key in top_level_keys):
            score += 2
        return score

    def _score_incident_item(self, item: dict[str, Any], query_tokens: set[str]) -> int:
        flow_id = _normalize(str(item.get("flow_id") or ""))
        root_cause = item.get("root_cause", {}) or {}
        message = _normalize(str(root_cause.get("error_message") or item.get("last_message") or ""))
        dependency = _normalize(str(root_cause.get("suspected_dependency") or ""))
        score = 1
        if flow_id and flow_id in query_tokens:
            score += 3
        if dependency and dependency in query_tokens:
            score += 2
        if any(token in message for token in query_tokens if len(token) > 3):
            score += 2
        return score

    def _top_matches(
        self,
        items: list[dict[str, Any]],
        scorer,
        *,
        limit: int,
    ) -> list[dict[str, Any]]:
        scored: list[tuple[int, dict[str, Any]]] = []
        for item in items:
            score = int(scorer(item))
            if score > 0:
                scored.append((score, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored[:limit]]

    def _format_route_block(self, item: dict[str, Any]) -> str:
        methods = ",".join(item.get("methods", []))
        return "\n".join(
            [
                "[VERIFIED_FROM_CODE]",
                "artifact=route",
                f"path={item.get('path')}",
                f"methods={methods}",
                f"handler={item.get('handler')}",
                f"owner_path={item.get('owner_path')}",
                f"line={item.get('lineno')}",
            ]
        )

    def _format_module_block(self, item: dict[str, Any]) -> str:
        imports = ", ".join(item.get("imports", [])[:6]) or "none"
        symbols = ", ".join(
            f"{symbol.get('name')}({symbol.get('kind')}@{symbol.get('lineno')})"
            for symbol in item.get("symbols", [])[:8]
        ) or "none"
        return "\n".join(
            [
                "[VERIFIED_FROM_CODE]",
                "artifact=python_module",
                f"path={item.get('path')}",
                f"module_id={item.get('module_id')}",
                f"live_lane={item.get('live_lane')}",
                "exists=true",
                f"imports={imports}",
                f"symbols={symbols}",
            ]
        )

    def _format_path_block(self, item: dict[str, Any], *, artifact: str) -> str:
        return "\n".join(
            [
                "[VERIFIED_FROM_CODE]",
                f"artifact={artifact}",
                f"path={item.get('path')}",
                "exists=true",
            ]
        )

    def _read_excerpt(self, path: Path, *, max_lines: int = 18) -> str:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return ""
        kept = [line.rstrip() for line in lines if line.strip()]
        return "\n".join(kept[:max_lines]).strip()

    def _format_state_block(self, item: dict[str, Any], query_tokens: set[str]) -> str:
        state_path = self._resolve_state_path(item)
        payload = self._load_json(state_path)
        lines = [
            "[VERIFIED_FROM_RUNTIME_STATE]",
            f"file={item.get('name')}",
            f"path={state_path}",
        ]
        if payload:
            summary = self._summarize_state_payload(payload, query_tokens)
            lines.append(f"selected_values={summary}")
        top_level_keys = ", ".join(str(key) for key in item.get("top_level_keys", [])[:12])
        lines.append(f"available_keys={top_level_keys}")
        return "\n".join(lines)

    def _format_incident_block(self, item: dict[str, Any]) -> str:
        root_cause = item.get("root_cause", {}) or {}
        return "\n".join(
            [
                "[INFERRED_FROM_GRAPH_OR_TRACE]",
                "artifact=graph_incident",
                f"trace_id={item.get('trace_id')}",
                f"flow_id={item.get('flow_id')}",
                f"status={item.get('status')}",
                f"root_node={root_cause.get('node_id')}",
                f"suspected_dependency={root_cause.get('suspected_dependency')}",
                f"root_message={root_cause.get('error_message') or item.get('last_message')}",
            ]
        )

    def _format_trace_replay_block(self, payload: dict[str, Any]) -> str:
        root_cause = payload.get("root_cause", {}) or {}
        return "\n".join(
            [
                "[INFERRED_FROM_GRAPH_OR_TRACE]",
                "artifact=trace_replay",
                f"trace_id={payload.get('trace_id')}",
                f"flow_id={payload.get('flow_id')}",
                f"trace_status={payload.get('trace_status')}",
                f"root_node={root_cause.get('node_id')}",
                f"suspected_dependency={root_cause.get('suspected_dependency')}",
                f"root_message={root_cause.get('error_message')}",
            ]
        )

    def _format_trace_compare_block(self, payload: dict[str, Any]) -> str:
        remaining = ",".join(str(item) for item in payload.get("remaining_failed_nodes", [])[:8]) or "none"
        return "\n".join(
            [
                "[INFERRED_FROM_GRAPH_OR_TRACE]",
                "artifact=trace_compare",
                f"before_trace_id={payload.get('before_trace_id')}",
                f"after_trace_id={payload.get('after_trace_id')}",
                f"resolved={payload.get('resolved')}",
                f"status_changed={payload.get('status_changed')}",
                f"remaining_failed_nodes={remaining}",
            ]
        )

    def _lane_counts(self, modules: list[dict[str, Any]]) -> dict[str, int]:
        counts: dict[str, int] = {}
        for module in modules:
            lane = str(module.get("live_lane") or "unknown")
            counts[lane] = counts.get(lane, 0) + 1
        return counts

    def _summarize_state_payload(self, payload: dict[str, Any], query_tokens: set[str]) -> str:
        selected_keys: list[str] = []
        preferred_keys = {"status", "overall_status", "operational_status", "message", "updated_at"}
        for key in payload.keys():
            normalized_key = _normalize(str(key))
            if key in preferred_keys or any(token in normalized_key for token in query_tokens):
                selected_keys.append(str(key))
        if not selected_keys:
            selected_keys = [str(key) for key in list(payload.keys())[:6]]
        parts = [f"{key}={self._format_value(payload.get(key))}" for key in selected_keys[:8]]
        return "; ".join(parts)

    def _format_value(self, value: Any) -> str:
        if value is None or isinstance(value, (bool, int, float, str)):
            return json.dumps(value, ensure_ascii=False)
        if isinstance(value, list):
            if not value:
                return "[]"
            preview = [self._format_value(item) for item in value[:4]]
            suffix = "" if len(value) <= 4 else f", ... len={len(value)}"
            return "[" + ", ".join(preview) + suffix + "]"
        if isinstance(value, dict):
            keys = ", ".join(list(value.keys())[:6])
            return f"dict(keys={keys})"
        return value.__class__.__name__

    def _resolve_state_path(self, item: dict[str, Any]) -> Path:
        raw_path = str(item.get("path") or "")
        path = Path(raw_path)
        if path.is_absolute():
            return path
        return self.state_dir / str(item.get("name") or raw_path)

    def _load_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}


def _normalize(text: str) -> str:
    lowered = text.lower().strip()
    folded = unicodedata.normalize("NFKD", lowered)
    folded = folded.replace("đ", "d")
    return "".join(ch for ch in folded if not unicodedata.combining(ch))


def _tokenize(text: str) -> set[str]:
    return {token for token in re.split(r"[^a-z0-9_/.:-]+", text) if token}


def _artifact_tokens(text: str) -> set[str]:
    normalized = _normalize(text.replace("-", " ").replace("_", " ").replace(".", " "))
    return {token for token in normalized.split() if token}


def _looks_like_external_benchmark_task(query: str, normalized: str) -> bool:
    raw = str(query or "").lower()
    if any(marker in raw for marker in EXTERNAL_BENCHMARK_MARKERS):
        return True
    if EXTERNAL_REPO_RE.search(raw) and ("issue:" in raw or "instance:" in raw or "problem_statement" in raw):
        return True
    if ("repository:" in raw and "issue:" in raw and "instance:" in raw) and "jarvis" not in normalized:
        return True
    if ("http://" in raw or "https://" in raw) and "jarvis" not in normalized and "javis" not in normalized:
        return True
    return False


def _looks_like_local_path(path: str) -> bool:
    normalized = str(path or "").lower().replace("\\", "/").lstrip("./")
    if not normalized:
        return False
    if normalized == "main.py":
        return True
    if "/" not in normalized and normalized.endswith(".md"):
        return True
    return normalized.startswith(LOCAL_PATH_PREFIXES)


def _route_hits_excluding_file_paths(query: str, file_hits: list[str]) -> list[str]:
    normalized_files = [str(item).lower().replace("\\", "/") for item in file_hits]
    route_hits: list[str] = []
    for hit in ROUTE_RE.findall(query):
        normalized_hit = str(hit).lower().lstrip("/")
        if normalized_hit and any(normalized_hit in file_hit for file_hit in normalized_files):
            continue
        route_hits.append(hit)
    return route_hits


def _has_strong_self_signal(normalized: str) -> bool:
    if EXTERNAL_REPO_CONTEXT_RE.search(normalized) and "jarvis" not in normalized and "javis" not in normalized:
        return False
    specific_hints = tuple(item for item in SELF_HINTS if item != "repo")
    if _contains_any(normalized, specific_hints):
        return True
    return bool(SELF_REPO_CONTEXT_RE.search(normalized))


def _should_force_incident_query(normalized: str) -> bool:
    text = str(normalized or "").strip()
    if not text:
        return False
    explicit_trace_markers = (
        "loi cuoi cung",
        "trace",
        "replay",
        "incident",
        "failure registry",
        "failure_registry",
        "chan doan",
        "dinh tuyen sai",
        "route sai",
        "router sai",
        "root cause",
        "dependency",
        "node",
        "graph incident",
    )
    if _contains_any(text, explicit_trace_markers):
        return True
    if "error" in text and ("trace" in text or "incident" in text or "runtime" in text):
        return True
    return False


def _should_allow_implementation_query(
    *,
    normalized: str,
    route_hits: list[str],
    local_file_hits: list[str],
    code_file_hits: list[str],
) -> bool:
    if route_hits or local_file_hits or code_file_hits:
        return True
    explicit_markers = (
        "nam o dau",
        "o dau",
        "route",
        "router",
        "endpoint",
        "handler",
        "owner_path",
        "line number",
        "symbols",
        "file",
        "module",
        "source",
        "source code",
        "class",
        "function",
        "script",
        ".py",
        ".ps1",
        ".html",
    )
    return _contains_any(normalized, explicit_markers)


def _contains_any(text: str, phrases: tuple[str, ...]) -> bool:
    for phrase in phrases:
        if " " in phrase or not phrase.replace("_", "").isalnum():
            if phrase in text:
                return True
            continue
        if re.search(rf"\b{re.escape(phrase)}\b", text):
            return True
    return False


def _score_hint_matches(text: str, phrases: tuple[str, ...]) -> int:
    return sum(1 for phrase in phrases if phrase in text)
