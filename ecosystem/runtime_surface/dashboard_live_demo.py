"""Wiring for dashboard live-demo snapshots used by orchestrator and HTTP API.

`apps.api` registers the factory once module globals exist; orchestrator calls
`get_dashboard_live_demo_payload()` without importing `apps`.
"""

from __future__ import annotations

from typing import Any, Callable

_dashboard_live_demo_factory: Callable[[], dict[str, Any]] | None = None


def set_dashboard_live_demo_factory(factory: Callable[[], dict[str, Any]] | None) -> None:
    """Set or clear the builder (typically ``apps.api._dashboard_live_demo_payload``)."""
    global _dashboard_live_demo_factory
    _dashboard_live_demo_factory = factory


def get_dashboard_live_demo_payload() -> dict[str, Any]:
    """Return the internal live-demo snapshot structure used by runtime callers."""
    if _dashboard_live_demo_factory is None:
        raise RuntimeError(
            "Dashboard live demo is not wired: import apps.api (or call set_dashboard_live_demo_factory) "
            "before run_turn needs live snapshots."
        )
    return _dashboard_live_demo_factory()
