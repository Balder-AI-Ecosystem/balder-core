"""G1 pilot: TaskRequest/TaskResult mapping for chat turns."""

import unittest

from ecosystem.runtime.orchestrator_turn_contract import (
    CHAT_TURN_CAPABILITY,
    build_chat_turn_task_request,
    turn_response_dict_to_task_result,
)


class OrchestratorTurnContractTests(unittest.TestCase):
    def test_build_chat_turn_task_request_validates(self) -> None:
        req = build_chat_turn_task_request("hello", "sess-1", task_id="tid-1")
        self.assertEqual(req.task_id, "tid-1")
        self.assertEqual(req.task_type, "chat_turn")
        self.assertEqual(req.capability, CHAT_TURN_CAPABILITY)
        self.assertEqual(req.session_id, "sess-1")
        self.assertEqual(req.validate(), [])

    def test_turn_response_maps_completed(self) -> None:
        tr = turn_response_dict_to_task_result(
            "tid-2",
            {"content": "ok", "session_id": "s", "model": "m", "intent": "x", "mode": "chat"},
        )
        self.assertEqual(tr.task_id, "tid-2")
        self.assertEqual(tr.status, "completed")
        self.assertEqual(tr.validate(), [])

    def test_turn_response_maps_failed_on_model_error_copy(self) -> None:
        tr = turn_response_dict_to_task_result(
            "tid-3",
            {
                "content": "Local model request failed or is still loading.",
                "session_id": "s",
            },
        )
        self.assertEqual(tr.status, "failed")
        self.assertEqual(tr.failure_category, "external_service")
        self.assertEqual(tr.validate(), [])

    def test_turn_response_maps_awaiting_confirmation(self) -> None:
        tr = turn_response_dict_to_task_result(
            "tid-4",
            {
                "content": "Please confirm",
                "pending_action": {"action": "desktop_tool_confirmation"},
            },
        )
        self.assertEqual(tr.status, "awaiting_confirmation")

    def test_turn_response_does_not_block_on_empty_advisory_error(self) -> None:
        tr = turn_response_dict_to_task_result(
            "tid-5",
            {"content": "ok", "reasoning_advisory": {"error": None, "used": False}},
        )
        self.assertEqual(tr.status, "completed")

    def test_turn_response_blocked_on_advisory_error_string(self) -> None:
        tr = turn_response_dict_to_task_result(
            "tid-6",
            {"content": "x", "reasoning_advisory": {"error": "ollama timeout", "used": False}},
        )
        self.assertEqual(tr.status, "blocked")


if __name__ == "__main__":
    unittest.main()
