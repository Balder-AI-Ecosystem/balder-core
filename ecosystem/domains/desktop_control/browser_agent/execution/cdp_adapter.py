from __future__ import annotations

from typing import Any, Callable

EvaluateFn = Callable[[str, str | None], dict[str, Any]]


class CdpExecutionAdapter:
    """Binds a CDP/runtime-eval callable (injected) so this module stays import-safe."""

    def __init__(self, evaluate_fn: EvaluateFn | None = None) -> None:
        self._evaluate_fn = evaluate_fn

    def evaluate_js(self, expression: str, *, target_url: str | None = None) -> dict[str, Any]:
        if self._evaluate_fn is None:
            return {"status": "failed", "detail": "cdp evaluate not bound", "evidence": {}}
        return dict(self._evaluate_fn(expression, target_url))
