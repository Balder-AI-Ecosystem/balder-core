from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.graph.schema import FlowDefinition, get_flow_definition


MAX_RECENT_TRACES = 10
MAX_TIMELINE_EVENTS = 80
TERMINAL_NODE_STATUSES = {"success", "error", "warning", "timeout", "skipped"}
ERROR_TAXONOMY = (
    ("permission denied", "permission_error"),
    ("connection refused", "dependency_down"),
    ("docker api", "dependency_down"),
    ("timeout", "timeout"),
    ("schema", "schema_mismatch"),
    ("keyerror", "schema_mismatch"),
    ("empty retrieval", "empty_context"),
    ("no relevant nodes returned", "empty_context"),
    ("tool", "tool_failure"),
)
DEPENDENCY_HINTS: dict[str, tuple[str, ...]] = {
    "dependency_down": ("ollama_server", "docker_daemon", "network_sources", "runtime_service"),
    "timeout": ("reasoning_model", "judge_model", "sandbox_runner", "network_sources"),
    "schema_mismatch": ("knowledge_base", "eval_registry", "model_registry"),
    "permission_error": ("sandbox_policy", "repo_workspace", "state_store"),
    "empty_context": ("knowledge_base", "graph_context", "research_queue"),
    "tool_failure": ("sandbox_runner", "promotion_gate", "runtime_scheduler"),
    "runtime_error": ("ollama_server", "docker_daemon", "runtime_service"),
}


class GraphResolver:
    def __init__(self) -> None:
        settings = get_settings()
        self.graph_root = settings.external_brain_dir / "graph_system"

    def resolve_flow(self, *, flow_id: str | None = None, mode: str | None = None, intent: str | None = None) -> FlowDefinition:
        if flow_id:
            return get_flow_definition(flow_id)
        if mode == "research" or intent in {"internal_evolution", "external_research"}:
            return get_flow_definition("research_lab")
        return get_flow_definition("chat")

    def resolve_context_files(
        self,
        *,
        flow_id: str | None = None,
        mode: str | None = None,
        intent: str | None = None,
    ) -> list[Path]:
        flow = self.resolve_flow(flow_id=flow_id, mode=mode, intent=intent)
        common = [
            self.graph_root / "README.md",
            self.graph_root / "architecture_graph" / "core_runtime_topology.md",
            self.graph_root / "dependency_graph" / "core_runtime_dependencies.md",
        ]
        if flow.flow_id in {"chat", "research_lab"}:
            common.insert(
                1,
                self.graph_root / "architecture_graph" / "runtime_operational_flow.md",
            )
            common.append(self.graph_root / "relationships" / "core_runtime_relationships.md")
        return [path for path in common if path.exists()]

    def build_context(
        self,
        *,
        flow_id: str | None = None,
        mode: str | None = None,
        intent: str | None = None,
        max_chars: int = 2200,
    ) -> str:
        flow = self.resolve_flow(flow_id=flow_id, mode=mode, intent=intent)
        node_chain = " -> ".join(node.label for node in flow.nodes)
        edge_lines = []
        for edge in flow.edges[:6]:
            suffix = f" ({edge.label})" if edge.label else ""
            edge_lines.append(f"- {edge.source} -> {edge.target}{suffix}")
        blocks = [
            "[GRAPH_FLOW]",
            f"flow_id={flow.flow_id}",
            f"label={flow.label}",
            f"node_chain={node_chain}",
            "critical_edges:",
            *edge_lines,
        ]
        for path in self.resolve_context_files(flow_id=flow.flow_id):
            snippet = self._file_snippet(path)
            if not snippet:
                continue
            try:
                relative = path.relative_to(self.graph_root)
            except ValueError:
                relative = path
            blocks.extend(
                [
                    "",
                    f"[GRAPH_SOURCE] {relative.as_posix()}",
                    snippet,
                ]
            )
            if len("\n".join(blocks)) >= max_chars:
                break
        context = "\n".join(blocks).strip()
        return context[:max_chars].strip()

    def _file_snippet(self, path: Path, *, max_lines: int = 10) -> str:
        try:
            lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return ""
        kept: list[str] = []
        for line in lines:
            stripped = line.strip()
            if not stripped:
                continue
            kept.append(stripped)
            if len(kept) >= max_lines:
                break
        return "\n".join(kept)


class GraphRuntimeMonitor:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        logs_dir: Path | None = None,
        graph_root: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.logs_dir = logs_dir or settings.logs_dir
        self.graph_path = self.state_dir / "live_execution_graph.json"
        self.index_path = self.state_dir / "trace_index.json"
        self.incident_store_path = self.state_dir / "graph_incidents.json"
        self.replay_path = self.state_dir / "latest_trace_replay.json"
        self.compare_path = self.state_dir / "latest_trace_compare.json"
        self.trace_log_path = self.logs_dir / "execution_traces.jsonl"
        self.graph_root = graph_root or (settings.external_brain_dir / "graph_system")
        self.incident_report_path = self.graph_root / "decision_graph" / "runtime_incidents.md"
        self.resolver = GraphResolver()

    def start_trace(
        self,
        *,
        trace_id: str,
        flow_id: str | None,
        trace_kind: str,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        state = self._read_state()
        flow = self.resolver.resolve_flow(flow_id=flow_id, mode=metadata.get("mode") if metadata else None, intent=metadata.get("intent") if metadata else None)
        trace = self._find_trace(state, trace_id)
        if trace is None:
            trace = self._build_trace(trace_id=trace_id, trace_kind=trace_kind, flow=flow, metadata=metadata or {})
            state["recent_traces"].append(trace)
        else:
            self._apply_flow(trace, flow)
            trace["metadata"].update(metadata or {})
            trace["trace_kind"] = trace_kind or trace.get("trace_kind") or "request"
            trace["status"] = "running"
        state["active_trace_id"] = trace_id
        state["updated_at"] = self._utc_now()
        self._trim_recent(state)
        self._write_state(state)
        self._write_index(state)

    def update_trace(self, *, trace_id: str, flow_id: str | None = None, metadata: dict[str, Any] | None = None) -> None:
        state = self._read_state()
        trace = self._find_trace(state, trace_id)
        if trace is None:
            self.start_trace(trace_id=trace_id, flow_id=flow_id, trace_kind="request", metadata=metadata or {})
            return
        if flow_id:
            self._apply_flow(trace, self.resolver.resolve_flow(flow_id=flow_id))
        if metadata:
            trace["metadata"].update(metadata)
        trace["updated_at"] = self._utc_now()
        state["updated_at"] = trace["updated_at"]
        self._write_state(state)
        self._write_index(state)

    def complete_trace(self, *, trace_id: str, status: str, message: str | None = None) -> None:
        state = self._read_state()
        trace = self._find_trace(state, trace_id)
        if trace is None:
            return
        trace["status"] = status
        trace["ended_at"] = self._utc_now()
        trace["updated_at"] = trace["ended_at"]
        if message:
            trace["last_message"] = message
        for node in trace["nodes"]:
            if node["status"] == "running":
                node["status"] = "success" if status == "completed" else "warning"
                node["ended_at"] = trace["ended_at"]
        trace["root_cause"] = self._derive_root_cause(trace)
        self._writeback_incident(trace)
        if status == "completed":
            self.compare_traces(after_trace_id=trace_id)
        if state.get("active_trace_id") == trace_id:
            state["active_trace_id"] = None
        state["updated_at"] = trace["updated_at"]
        self._write_state(state)
        self._write_index(state)

    def record_event(self, event: dict[str, Any]) -> None:
        trace_id = event.get("trace_id")
        if not trace_id:
            return

        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        flow_id = event.get("flow_id") or payload.get("flow_id")
        state = self._read_state()
        trace = self._find_trace(state, trace_id)
        if trace is None:
            flow = self.resolver.resolve_flow(flow_id=flow_id, mode=payload.get("mode"), intent=payload.get("intent"))
            trace = self._build_trace(
                trace_id=trace_id,
                trace_kind=str(event.get("trace_kind") or "request"),
                flow=flow,
                metadata={
                    "mode": payload.get("mode"),
                    "intent": payload.get("intent"),
                    "message": payload.get("message"),
                },
            )
            state["recent_traces"].append(trace)

        if flow_id and flow_id != trace.get("flow_id"):
            self._apply_flow(trace, self.resolver.resolve_flow(flow_id=flow_id))

        node_id = event.get("node_id") or self._resolve_node_id(trace, event)
        status = self._event_status(event)
        timestamp = str(event.get("ts") or self._utc_now())
        message = str(payload.get("message") or event.get("kind") or "")
        self._promote_previous_running_node(trace, node_id, timestamp)
        node = self._ensure_node(trace, node_id=node_id, label=self._node_label(trace, node_id))
        node["status"] = status
        node["last_event_at"] = timestamp
        node["last_step"] = str(payload.get("step") or "")
        node["last_message"] = message
        node["span_id"] = event.get("span_id")
        node["parent_span_id"] = event.get("parent_span_id")
        node["event_count"] = int(node.get("event_count", 0)) + 1
        node["artifacts"] = {
            key: value
            for key, value in payload.items()
            if str(key).endswith("_path") and value
        }
        if not node.get("started_at"):
            node["started_at"] = timestamp
        if status in TERMINAL_NODE_STATUSES:
            node["ended_at"] = timestamp

        error_message = ""
        if status in {"error", "warning", "timeout"}:
            error_message = self._error_message(event)
            node["error_message"] = error_message
            node["error_type"] = self._classify_error(error_message)
            node["dependency_health"] = self._update_dependency_health(node, node["error_type"], status)
            trace["status"] = "error" if status == "error" else "warning"
            trace["last_message"] = error_message or message
        elif status == "running":
            node["dependency_health"] = self._update_dependency_health(node, None, status)
            trace["status"] = "running"
            trace["last_message"] = message
        elif status == "success":
            node["dependency_health"] = self._update_dependency_health(node, None, status)

        timeline = trace.setdefault("timeline", [])
        timeline.append(
            {
                "ts": timestamp,
                "kind": str(event.get("kind") or "unknown"),
                "step": str(payload.get("step") or ""),
                "node_id": node_id,
                "status": status,
                "message": message,
                "span_id": event.get("span_id"),
                "parent_span_id": event.get("parent_span_id"),
            }
        )
        trace["timeline"] = timeline[-MAX_TIMELINE_EVENTS:]
        trace["updated_at"] = timestamp
        trace["root_cause"] = self._derive_root_cause(trace)
        state["active_trace_id"] = trace_id
        state["updated_at"] = timestamp
        self._trim_recent(state)
        self._write_state(state)
        self._write_index(state)
        self._append_trace_event(event, node_id=node_id, status=status)

        if self._is_terminal_event(event):
            self.complete_trace(
                trace_id=trace_id,
                status="completed" if status != "error" else "error",
                message=message,
            )

    def snapshot(self) -> dict[str, Any]:
        return self._read_state()

    def replay_last_failed_trace(self, *, trace_id: str | None = None) -> dict[str, Any]:
        state = self._read_state()
        incidents = self._read_incident_state().get("items", [])
        target = self._select_replay_trace(state, incidents, trace_id=trace_id)
        if not target:
            payload = {
                "generated_at": self._utc_now(),
                "status": "empty",
                "message": "No failed trace is available for replay.",
                "trace_id": trace_id,
                "items": [],
            }
            self._write_replay(payload)
            return payload

        trace_events = self._read_trace_events(str(target.get("trace_id")))
        payload = {
            "generated_at": self._utc_now(),
            "status": "ready",
            "message": "Replay generated from the latest failed trace.",
            "trace_id": target.get("trace_id"),
            "trace_kind": target.get("trace_kind"),
            "flow_id": target.get("flow_id"),
            "flow_label": target.get("flow_label"),
            "trace_status": target.get("status"),
            "started_at": target.get("started_at"),
            "ended_at": target.get("ended_at"),
            "root_cause": deepcopy(target.get("root_cause")),
            "event_count": len(trace_events),
            "step_path": self._step_path(trace_events),
            "node_path": self._node_path(trace_events),
            "terminal_event": trace_events[-1] if trace_events else None,
            "items": trace_events[-40:],
        }
        self._write_replay(payload)
        return payload

    def compare_traces(
        self,
        *,
        before_trace_id: str | None = None,
        after_trace_id: str | None = None,
    ) -> dict[str, Any]:
        state = self._read_state()
        incidents = self._read_incident_state().get("items", [])
        before = self._select_compare_before(
            state,
            incidents,
            trace_id=before_trace_id,
            after_trace_id=after_trace_id,
        )
        after = self._select_compare_after(state, before=before, trace_id=after_trace_id)
        if not before or not after:
            payload = {
                "generated_at": self._utc_now(),
                "status": "empty",
                "message": "Not enough trace history is available for comparison.",
                "before_trace_id": before_trace_id,
                "after_trace_id": after_trace_id,
            }
            self._write_compare(payload)
            return payload

        before_events = self._read_trace_events(str(before.get("trace_id")))
        after_events = self._read_trace_events(str(after.get("trace_id")))
        before_root = deepcopy(before.get("root_cause") or {})
        after_root = deepcopy(after.get("root_cause") or {})
        before_failed_nodes = self._failed_node_ids(before)
        after_failed_nodes = self._failed_node_ids(after)
        payload = {
            "generated_at": self._utc_now(),
            "status": "ready",
            "message": "Trace comparison generated from before/after runs.",
            "flow_id": after.get("flow_id") or before.get("flow_id"),
            "flow_label": after.get("flow_label") or before.get("flow_label"),
            "before_trace_id": before.get("trace_id"),
            "after_trace_id": after.get("trace_id"),
            "before": self._trace_summary(before),
            "after": self._trace_summary(after),
            "resolved": bool(before_failed_nodes) and not bool(after_failed_nodes),
            "status_changed": before.get("status") != after.get("status"),
            "root_cause_changed": before_root.get("node_id") != after_root.get("node_id"),
            "dependency_changed": before_root.get("suspected_dependency") != after_root.get("suspected_dependency"),
            "recovered_nodes": sorted(before_failed_nodes - after_failed_nodes),
            "remaining_failed_nodes": sorted(after_failed_nodes),
            "step_path_before": self._step_path(before_events),
            "step_path_after": self._step_path(after_events),
            "node_path_before": self._node_path(before_events),
            "node_path_after": self._node_path(after_events),
        }
        self._write_compare(payload)
        return payload

    def _build_trace(
        self,
        *,
        trace_id: str,
        trace_kind: str,
        flow: FlowDefinition,
        metadata: dict[str, Any],
    ) -> dict[str, Any]:
        now = self._utc_now()
        trace = {
            "trace_id": trace_id,
            "trace_kind": trace_kind,
            "flow_id": flow.flow_id,
            "flow_label": flow.label,
            "status": "running",
            "started_at": now,
            "ended_at": None,
            "updated_at": now,
            "last_message": "Trace initialized.",
            "metadata": dict(metadata),
            "nodes": [self._node_payload(node) for node in flow.nodes],
            "edges": [asdict(edge) for edge in flow.edges],
            "step_map": dict(flow.step_map),
            "timeline": [],
            "incident_written_at": None,
            "root_cause": None,
        }
        self._apply_flow(trace, flow)
        return trace

    def _apply_flow(self, trace: dict[str, Any], flow: FlowDefinition) -> None:
        existing = {item["node_id"]: item for item in trace.get("nodes", [])}
        nodes = []
        for node in flow.nodes:
            payload = existing.get(node.node_id) or self._node_payload(node)
            payload["label"] = node.label
            payload["category"] = node.category
            payload["dependencies"] = list(node.dependencies)
            health = payload.get("dependency_health") or {}
            health_dependencies = [item.get("dependency") for item in health.get("items", [])]
            payload["dependency_health"] = (
                health if health_dependencies == list(node.dependencies) else self._default_dependency_health(node.dependencies)
            )
            payload["upstream_nodes"] = self._upstream_nodes(flow, node.node_id)
            nodes.append(payload)
        trace["nodes"] = nodes
        trace["edges"] = [asdict(edge) for edge in flow.edges]
        trace["flow_id"] = flow.flow_id
        trace["flow_label"] = flow.label
        trace["step_map"] = dict(flow.step_map)

    def _node_payload(self, node) -> dict[str, Any]:
        return {
            "node_id": node.node_id,
            "label": node.label,
            "category": node.category,
            "dependencies": list(node.dependencies),
            "dependency_health": self._default_dependency_health(node.dependencies),
            "suspected_dependency": None,
            "upstream_nodes": [],
            "status": "idle",
            "started_at": None,
            "ended_at": None,
            "last_event_at": None,
            "last_step": None,
            "last_message": None,
            "event_count": 0,
            "error_type": None,
            "error_message": None,
            "artifacts": {},
            "span_id": None,
            "parent_span_id": None,
        }

    def _find_trace(self, state: dict[str, Any], trace_id: str) -> dict[str, Any] | None:
        for trace in state.get("recent_traces", []):
            if trace.get("trace_id") == trace_id:
                return trace
        return None

    def _resolve_node_id(self, trace: dict[str, Any], event: dict[str, Any]) -> str:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        step = str(payload.get("step") or "").upper()
        if step and step in trace.get("step_map", {}):
            return str(trace["step_map"][step])
        if str(event.get("kind") or "") == "turn_completed":
            return "response"
        if str(event.get("kind") or "") == "error":
            current = self._current_running_node(trace)
            return current["node_id"] if current else "processing"
        return step.lower() if step else "processing"

    def _node_label(self, trace: dict[str, Any], node_id: str) -> str:
        for node in trace.get("nodes", []):
            if node["node_id"] == node_id:
                return node["label"]
        return node_id.replace("_", " ").title()

    def _ensure_node(self, trace: dict[str, Any], *, node_id: str, label: str) -> dict[str, Any]:
        for node in trace.get("nodes", []):
            if node["node_id"] == node_id:
                return node
        payload = {
            "node_id": node_id,
            "label": label,
            "category": "dynamic",
            "dependencies": [],
            "dependency_health": self._default_dependency_health(()),
            "suspected_dependency": None,
            "upstream_nodes": [],
            "status": "idle",
            "started_at": None,
            "ended_at": None,
            "last_event_at": None,
            "last_step": None,
            "last_message": None,
            "event_count": 0,
            "error_type": None,
            "error_message": None,
            "artifacts": {},
            "span_id": None,
            "parent_span_id": None,
        }
        trace.setdefault("nodes", []).append(payload)
        return payload

    def _current_running_node(self, trace: dict[str, Any]) -> dict[str, Any] | None:
        running = [node for node in trace.get("nodes", []) if node.get("status") == "running"]
        if not running:
            return None
        running.sort(key=lambda item: item.get("last_event_at") or "")
        return running[-1]

    def _promote_previous_running_node(self, trace: dict[str, Any], node_id: str, timestamp: str) -> None:
        current = self._current_running_node(trace)
        if current and current.get("node_id") != node_id:
            current["status"] = "success"
            current["ended_at"] = timestamp

    def _derive_root_cause(self, trace: dict[str, Any]) -> dict[str, Any] | None:
        nodes = trace.get("nodes", [])
        failed = [node for node in nodes if node.get("status") in {"error", "warning", "timeout"}]
        if not failed:
            return None
        failed.sort(key=lambda item: item.get("last_event_at") or "")
        root = failed[0]
        return {
            "node_id": root.get("node_id"),
            "label": root.get("label"),
            "status": root.get("status"),
            "error_type": root.get("error_type"),
            "error_message": root.get("error_message"),
            "suspected_dependency": root.get("suspected_dependency"),
            "upstream_nodes": list(root.get("upstream_nodes") or []),
            "dependency_health": deepcopy(root.get("dependency_health") or {}),
        }

    def _event_status(self, event: dict[str, Any]) -> str:
        kind = str(event.get("kind") or "")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        step = str(payload.get("step") or "").upper()
        if kind == "error":
            message = self._error_message(event)
            category = self._classify_error(message)
            if category == "timeout":
                return "timeout"
            return "error"
        if kind == "turn_completed":
            return "success"
        if step in {"DONE"}:
            return "success"
        if step in {"STOP"}:
            return "warning"
        return "running"

    def _is_terminal_event(self, event: dict[str, Any]) -> bool:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        kind = str(event.get("kind") or "")
        step = str(payload.get("step") or "").upper()
        return kind == "turn_completed" or step in {"DONE", "STOP"}

    def _error_message(self, event: dict[str, Any]) -> str:
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        message = str(payload.get("message") or payload.get("error") or "")
        return message.strip()

    def _classify_error(self, message: str) -> str | None:
        lowered = message.lower()
        for needle, label in ERROR_TAXONOMY:
            if needle in lowered:
                return label
        return "runtime_error" if message else None

    def _append_trace_event(self, event: dict[str, Any], *, node_id: str, status: str) -> None:
        payload = {
            "ts": event.get("ts"),
            "trace_id": event.get("trace_id"),
            "span_id": event.get("span_id"),
            "parent_span_id": event.get("parent_span_id"),
            "flow_id": event.get("flow_id"),
            "trace_kind": event.get("trace_kind"),
            "kind": event.get("kind"),
            "node_id": node_id,
            "status": status,
            "payload": event.get("payload", {}),
        }
        self.trace_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.trace_log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def _trim_recent(self, state: dict[str, Any]) -> None:
        traces = state.get("recent_traces", [])
        traces.sort(key=lambda item: item.get("updated_at") or "", reverse=True)
        state["recent_traces"] = traces[:MAX_RECENT_TRACES]

    def _write_state(self, state: dict[str, Any]) -> None:
        self.graph_path.parent.mkdir(parents=True, exist_ok=True)
        self.graph_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def _write_index(self, state: dict[str, Any]) -> None:
        index = {
            "updated_at": state.get("updated_at"),
            "active_trace_id": state.get("active_trace_id"),
            "items": [
                {
                    "trace_id": trace.get("trace_id"),
                    "trace_kind": trace.get("trace_kind"),
                    "flow_id": trace.get("flow_id"),
                    "flow_label": trace.get("flow_label"),
                    "status": trace.get("status"),
                    "started_at": trace.get("started_at"),
                    "ended_at": trace.get("ended_at"),
                    "root_cause": trace.get("root_cause"),
                }
                for trace in state.get("recent_traces", [])
            ],
        }
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")

    def _read_state(self) -> dict[str, Any]:
        if not self.graph_path.exists():
            return {
                "updated_at": None,
                "active_trace_id": None,
                "recent_traces": [],
            }
        try:
            return json.loads(self.graph_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {
                "updated_at": None,
                "active_trace_id": None,
                "recent_traces": [],
            }

    def _utc_now(self) -> str:
        return datetime.now(timezone.utc).isoformat()

    def _default_dependency_health(self, dependencies: tuple[str, ...] | list[str]) -> dict[str, Any]:
        deps = [str(dep) for dep in dependencies]
        return {
            "overall_status": "n/a" if not deps else "healthy",
            "suspected": None,
            "items": [{"dependency": dep, "status": "healthy"} for dep in deps],
        }

    def _upstream_nodes(self, flow_or_trace: FlowDefinition | dict[str, Any], node_id: str) -> list[str]:
        edges = flow_or_trace.edges if isinstance(flow_or_trace, FlowDefinition) else flow_or_trace.get("edges", [])
        upstream: list[str] = []
        for edge in edges:
            if hasattr(edge, "source") and hasattr(edge, "target"):
                source = edge.source
                target = edge.target
            else:
                source = edge.get("source")
                target = edge.get("target")
            if target == node_id and source:
                upstream.append(str(source))
        return upstream

    def _update_dependency_health(self, node: dict[str, Any], error_type: str | None, status: str) -> dict[str, Any]:
        dependencies = [str(dep) for dep in node.get("dependencies", [])]
        if not dependencies:
            return self._default_dependency_health(())

        suspected = None
        if status in {"error", "warning", "timeout"}:
            suspected = self._suspected_dependency(
                node,
                error_type=error_type,
                message=str(node.get("error_message") or node.get("last_message") or ""),
            )
        items: list[dict[str, str]] = []
        for dependency in dependencies:
            dep_status = "healthy"
            if suspected and dependency == suspected:
                dep_status = "error" if status == "error" else "warn"
            items.append({"dependency": dependency, "status": dep_status})

        overall_status = "healthy"
        if any(item["status"] == "error" for item in items):
            overall_status = "error"
        elif any(item["status"] == "warn" for item in items):
            overall_status = "degraded"

        node["suspected_dependency"] = suspected
        return {
            "overall_status": overall_status,
            "suspected": suspected,
            "items": items,
        }

    def _suspected_dependency(self, node: dict[str, Any], *, error_type: str | None, message: str) -> str | None:
        dependencies = [str(dep) for dep in node.get("dependencies", [])]
        if not dependencies:
            return None

        lowered = message.lower()
        normalized_lookup = {
            dependency: dependency.lower().replace("_", " ").replace("-", " ")
            for dependency in dependencies
        }
        for dependency, normalized in normalized_lookup.items():
            if normalized and normalized in lowered:
                return dependency

        hinted = DEPENDENCY_HINTS.get(str(error_type or ""), ())
        for dependency in dependencies:
            if dependency in hinted:
                return dependency

        if len(dependencies) == 1 and error_type:
            return dependencies[0]
        return None

    def _writeback_incident(self, trace: dict[str, Any]) -> None:
        root = trace.get("root_cause")
        if not root or trace.get("incident_written_at"):
            return

        incident = {
            "trace_id": trace.get("trace_id"),
            "flow_id": trace.get("flow_id"),
            "flow_label": trace.get("flow_label"),
            "status": trace.get("status"),
            "started_at": trace.get("started_at"),
            "ended_at": trace.get("ended_at"),
            "root_cause": deepcopy(root),
            "last_message": trace.get("last_message"),
            "metadata": deepcopy(trace.get("metadata") or {}),
        }
        state = self._read_incident_state()
        items = [item for item in state.get("items", []) if item.get("trace_id") != trace.get("trace_id")]
        items.insert(0, incident)
        state["updated_at"] = self._utc_now()
        state["items"] = items[:25]
        self._write_incident_state(state)
        self._rewrite_incident_markdown(state["items"])
        trace["incident_written_at"] = state["updated_at"]

    def _read_incident_state(self) -> dict[str, Any]:
        if not self.incident_store_path.exists():
            return {"updated_at": None, "items": []}
        try:
            return json.loads(self.incident_store_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {"updated_at": None, "items": []}

    def _write_incident_state(self, payload: dict[str, Any]) -> None:
        self.incident_store_path.parent.mkdir(parents=True, exist_ok=True)
        self.incident_store_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _rewrite_incident_markdown(self, items: list[dict[str, Any]]) -> None:
        self.incident_report_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Runtime Incidents",
            "",
            "Auto-generated from live execution traces. Latest incidents stay at the top.",
        ]
        if not items:
            lines.extend(["", "- No incidents recorded."])
        for item in items[:20]:
            root = item.get("root_cause") or {}
            suspected = root.get("suspected_dependency") or "n/a"
            upstream = ", ".join(root.get("upstream_nodes") or []) or "n/a"
            lines.extend(
                [
                    "",
                    f"## {item.get('trace_id')}",
                    f"- flow: {item.get('flow_label') or item.get('flow_id') or 'unknown'}",
                    f"- status: {item.get('status') or 'unknown'}",
                    f"- root node: {root.get('label') or root.get('node_id') or 'unknown'}",
                    f"- error type: {root.get('error_type') or 'runtime_issue'}",
                    f"- suspected dependency: {suspected}",
                    f"- upstream nodes: {upstream}",
                    f"- message: {root.get('error_message') or item.get('last_message') or 'No detail.'}",
                    f"- ended at: {item.get('ended_at') or item.get('started_at') or 'n/a'}",
                ]
            )
        self.incident_report_path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")

    def _write_replay(self, payload: dict[str, Any]) -> None:
        self.replay_path.parent.mkdir(parents=True, exist_ok=True)
        self.replay_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _write_compare(self, payload: dict[str, Any]) -> None:
        self.compare_path.parent.mkdir(parents=True, exist_ok=True)
        self.compare_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _select_replay_trace(
        self,
        state: dict[str, Any],
        incidents: list[dict[str, Any]],
        *,
        trace_id: str | None,
    ) -> dict[str, Any] | None:
        if trace_id:
            for incident in incidents:
                if incident.get("trace_id") == trace_id:
                    return incident
            return self._find_trace(state, trace_id)

        if incidents:
            return incidents[0]

        recent = list(state.get("recent_traces", []))
        for trace in recent:
            root = trace.get("root_cause") or {}
            if trace.get("status") in {"error", "warning", "timeout"} or root:
                return trace
        return recent[0] if recent else None

    def _select_compare_before(
        self,
        state: dict[str, Any],
        incidents: list[dict[str, Any]],
        *,
        trace_id: str | None,
        after_trace_id: str | None,
    ) -> dict[str, Any] | None:
        recent = list(state.get("recent_traces", []))
        after = self._find_trace(state, after_trace_id) if after_trace_id else None
        if trace_id:
            for incident in incidents:
                if incident.get("trace_id") == trace_id:
                    return self._find_trace(state, trace_id) or incident
            return self._find_trace(state, trace_id)

        for incident in incidents:
            if not after:
                return self._find_trace(state, str(incident.get("trace_id") or "")) or incident
            if incident.get("trace_id") != after.get("trace_id") and (
                not after.get("flow_id") or incident.get("flow_id") == after.get("flow_id")
            ):
                incident_trace_id = str(incident.get("trace_id") or "")
                return self._find_trace(state, incident_trace_id) or incident

        for trace in recent:
            if trace.get("trace_id") == after_trace_id:
                continue
            if after and after.get("flow_id") and trace.get("flow_id") != after.get("flow_id"):
                continue
            if self._is_failed_trace(trace):
                return trace
        return None

    def _select_compare_after(
        self,
        state: dict[str, Any],
        *,
        before: dict[str, Any] | None,
        trace_id: str | None,
    ) -> dict[str, Any] | None:
        if trace_id:
            return self._find_trace(state, trace_id)
        if before is None:
            return None

        before_updated = str(before.get("updated_at") or before.get("ended_at") or "")
        candidates = []
        for trace in state.get("recent_traces", []):
            if trace.get("trace_id") == before.get("trace_id"):
                continue
            if before.get("flow_id") and trace.get("flow_id") != before.get("flow_id"):
                continue
            if str(trace.get("updated_at") or trace.get("ended_at") or "") < before_updated:
                continue
            candidates.append(trace)

        for trace in candidates:
            if self._is_healthy_trace(trace):
                return trace
        return candidates[0] if candidates else None

    def _read_trace_events(self, trace_id: str) -> list[dict[str, Any]]:
        if not self.trace_log_path.exists():
            return []
        items: list[dict[str, Any]] = []
        try:
            lines = self.trace_log_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return []
        for raw in lines:
            if not raw.strip():
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if payload.get("trace_id") != trace_id:
                continue
            items.append(payload)
        return items

    def _step_path(self, items: list[dict[str, Any]]) -> list[str]:
        path: list[str] = []
        for item in items:
            payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
            step = str(payload.get("step") or item.get("kind") or "").strip()
            if step and (not path or path[-1] != step):
                path.append(step)
        return path

    def _node_path(self, items: list[dict[str, Any]]) -> list[str]:
        path: list[str] = []
        for item in items:
            node_id = str(item.get("node_id") or "").strip()
            if node_id and (not path or path[-1] != node_id):
                path.append(node_id)
        return path

    def _failed_node_ids(self, trace: dict[str, Any]) -> set[str]:
        return {
            str(node.get("node_id"))
            for node in trace.get("nodes", [])
            if node.get("status") in {"error", "warning", "timeout"}
        }

    def _is_failed_trace(self, trace: dict[str, Any]) -> bool:
        if str(trace.get("status") or "") in {"error", "warning", "timeout"}:
            return True
        return bool(trace.get("root_cause"))

    def _is_healthy_trace(self, trace: dict[str, Any]) -> bool:
        return str(trace.get("status") or "") in {"completed", "success"} and not bool(trace.get("root_cause"))

    def _trace_summary(self, trace: dict[str, Any]) -> dict[str, Any]:
        return {
            "trace_id": trace.get("trace_id"),
            "status": trace.get("status"),
            "started_at": trace.get("started_at"),
            "ended_at": trace.get("ended_at"),
            "root_cause": deepcopy(trace.get("root_cause") or {}),
            "failed_nodes": sorted(self._failed_node_ids(trace)),
        }
