from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LocatorCandidate:
    kind: str
    value: str
    meta: dict[str, Any] = field(default_factory=dict)


def build_locator_candidates(
    *,
    role: str = "",
    name: str = "",
    testid: str = "",
    element_id: str = "",
    text: str = "",
) -> list[LocatorCandidate]:
    """Priority chain: role/name -> stable ids -> text heuristic."""

    out: list[LocatorCandidate] = []
    role = (role or "").strip()
    name = (name or "").strip()
    testid = (testid or "").strip()
    element_id = (element_id or "").strip()
    text = (text or "").strip()
    if role and name:
        out.append(LocatorCandidate("accessible", f"{role}:{name}", {"role": role, "name": name}))
    if testid:
        out.append(LocatorCandidate("testid", testid, {"selector": f'[data-testid="{testid}"]'}))
    if element_id:
        out.append(LocatorCandidate("id", element_id, {"selector": f"#{element_id}"}))
    if text:
        out.append(LocatorCandidate("text", text, {"contains": text}))
    return out
