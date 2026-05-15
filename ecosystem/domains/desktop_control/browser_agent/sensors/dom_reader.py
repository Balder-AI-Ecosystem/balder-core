from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DomOutline:
    tag_counts: dict[str, int] = field(default_factory=dict)
    interactive_hints: list[str] = field(default_factory=list)
    raw_node_count: int = 0


def read_dom_outline(extension_payload: dict[str, Any] | None) -> DomOutline:
    """Normalize extension/DOM reader output into a compact outline."""

    if not extension_payload:
        return DomOutline()
    nodes = extension_payload.get("nodes")
    if isinstance(nodes, list):
        raw_node_count = len(nodes)
    else:
        raw_node_count = int(extension_payload.get("node_count") or 0)
    tag_counts: dict[str, int] = {}
    hints: list[str] = []
    if isinstance(nodes, list):
        for n in nodes[:500]:
            if not isinstance(n, dict):
                continue
            tag = str(n.get("tag") or n.get("tagName") or "node").lower()
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
            if n.get("clickable") or n.get("isClickable"):
                text = str(n.get("text") or n.get("innerText") or "")[:80]
                if text:
                    hints.append(text)
    return DomOutline(tag_counts=tag_counts, interactive_hints=hints, raw_node_count=raw_node_count)
