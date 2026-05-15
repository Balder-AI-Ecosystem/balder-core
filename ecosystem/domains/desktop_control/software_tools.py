"""Backward-compatible import surface for desktop tools (G5 barrel).

:class:`~ecosystem.domains.desktop_control.tool_action_manager.ToolActionManager`
is implemented in ``tool_action_manager.py``. Prefer that module for new code;
``software_tools`` remains stable for existing imports.
"""

from __future__ import annotations

from .gui_tool_adapter import GuiToolAdapter
from .software_tool_models import PendingToolConfirmation, ToolActionRequest, ToolActionResult
from .tool_action_manager import ToolActionManager

__all__ = [
    "GuiToolAdapter",
    "PendingToolConfirmation",
    "ToolActionManager",
    "ToolActionRequest",
    "ToolActionResult",
]
