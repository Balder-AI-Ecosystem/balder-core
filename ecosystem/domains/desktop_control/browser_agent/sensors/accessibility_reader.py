from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AccessibilitySnapshot:
    nodes: list[dict[str, Any]] = field(default_factory=list)
    source: str = "accessibility"


def read_accessibility_snapshot(tree: dict[str, Any] | list[dict[str, Any]] | None) -> AccessibilitySnapshot:
    """Normalize CDP/accessibility-like payloads into a list of role/name nodes."""

    if tree is None:
        return AccessibilitySnapshot()
    if isinstance(tree, list):
        return AccessibilitySnapshot(nodes=[n for n in tree if isinstance(n, dict)])
    nodes = tree.get("nodes")
    if isinstance(nodes, list):
        return AccessibilitySnapshot(nodes=[n for n in nodes if isinstance(n, dict)], source="cdp")
    return AccessibilitySnapshot(nodes=[tree] if isinstance(tree, dict) else [])
