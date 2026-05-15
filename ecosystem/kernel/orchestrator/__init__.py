"""Stable import surface for turn routing and desktop-control helpers.

Implementation lives under ``ecosystem.runtime`` (orchestrator, kernel_router).
This package re-exports those callables so callers can depend on
``ecosystem.kernel.orchestrator`` instead of reaching into runtime modules.

P1 pilot: ``run_turn_as_task`` and ``orchestrator_turn_contract`` map chat turns to
``TaskRequest`` / ``TaskResult`` (see ``docs/architecture/kernel-module-alignment-gaps.md`` G1).
"""

from ecosystem.runtime.orchestrator import run_turn, run_turn_as_task
from ecosystem.runtime.kernel_router import (
    _build_desktop_action_tool_request,
    _control_for_desktop_action,
    _format_desktop_action_response,
)
from ecosystem.runtime.orchestrator_turn_contract import (
    CHAT_TURN_CAPABILITY,
    CHAT_TURN_TASK_TYPE,
    RUNTIME_MODULE_NAME,
    build_chat_turn_task_request,
    new_turn_task_id,
    turn_response_dict_to_task_result,
)

__all__ = [
    "_build_desktop_action_tool_request",
    "_control_for_desktop_action",
    "_format_desktop_action_response",
    "build_chat_turn_task_request",
    "CHAT_TURN_CAPABILITY",
    "CHAT_TURN_TASK_TYPE",
    "new_turn_task_id",
    "RUNTIME_MODULE_NAME",
    "run_turn",
    "run_turn_as_task",
    "turn_response_dict_to_task_result",
]

