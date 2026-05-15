"""Office domain implementation."""

from .module import OfficeAssistantModule
from .router import classify_office_handler_family, has_pending_office_confirmation, matches_office_turn

__all__ = [
    "OfficeAssistantModule",
    "classify_office_handler_family",
    "has_pending_office_confirmation",
    "matches_office_turn",
]
