from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class VerificationSpec:
    kind: str
    expected: Any = None


def verify_postconditions(
    specs: list[VerificationSpec],
    readers: dict[str, Callable[[], Any]],
) -> tuple[bool, str]:
    for spec in specs:
        reader = readers.get(spec.kind)
        if reader is None:
            return False, f"missing reader for {spec.kind}"
        value = reader()
        if spec.expected is not None and value != spec.expected:
            return False, f"{spec.kind} mismatch: {value!r} != {spec.expected!r}"
    return True, "ok"
