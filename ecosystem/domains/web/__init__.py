"""Web domain facade."""

from ecosystem.domains.memory.navigation import (
    NavigationDestination,
    NavigationMemory,
    NavigationReadRequest,
    NavigationSaveRequest,
    NavigationSaveResult,
    PreferredSiteSaveRequest,
    PreferredSiteSaveResult,
)

from .router import (
    classify_web_bucket,
    classify_web_handler_family,
    matches_web_turn,
    navigation_workflow_has_web_evidence,
)

__all__ = [
    "NavigationDestination",
    "NavigationMemory",
    "NavigationReadRequest",
    "NavigationSaveRequest",
    "NavigationSaveResult",
    "PreferredSiteSaveRequest",
    "PreferredSiteSaveResult",
    "classify_web_bucket",
    "classify_web_handler_family",
    "matches_web_turn",
    "navigation_workflow_has_web_evidence",
]
