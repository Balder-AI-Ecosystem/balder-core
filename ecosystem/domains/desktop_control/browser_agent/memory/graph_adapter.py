from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class GraphEdge:
    source: str
    target: str
    relation: str
    meta: dict[str, Any]


def project_trace_to_edges(events: list[dict[str, Any]]) -> list[GraphEdge]:
    """Minimal projection Page -> Action -> Result for intelligence graph ingestion."""

    edges: list[GraphEdge] = []
    prev: str | None = None
    for e in events:
        stage = str(e.get("stage") or "")
        name = str(e.get("name") or "")
        node = f"{stage}:{name}" if name else stage
        if prev:
            edges.append(GraphEdge(source=prev, target=node, relation="next", meta={"seq": e.get("seq")}))
        prev = node
    return edges
