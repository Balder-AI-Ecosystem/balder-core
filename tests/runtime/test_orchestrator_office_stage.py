import unittest
from unittest.mock import Mock, patch

from ecosystem.config import get_settings
from ecosystem.runtime import orchestrator
from ecosystem.runtime.office_turns import try_handle_office_turn


class _FakeMemoryModule:
    def save_history_message(self, history, role: str, message: str, *, meta=None) -> None:
        history.save(role, message, meta=meta)

    def assess_grounding(self, kb, knowledge_hits, **kwargs):
        del kb, knowledge_hits, kwargs
        return {"mode": "grounded", "confidence": 1.0}

    def knowledge_conflict_score(self, kb) -> float:
        del kb
        return 0.0


class OrchestratorOfficeStageTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_send_email_emits_office_belief_summary(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.save = Mock()
        emit = Mock()
        fake_office_module = Mock()
        fake_office_module.send_email = Mock(return_value={
            "status": "needs_confirmation",
            "detail": "pending",
            "recipient": "client@example.com",
            "subject": "Follow-up",
            "artifacts": [],
        })
        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            result = await try_handle_office_turn(
                message="gui mail den client@example.com tieu de Follow-up noi dung Here is the requested update.",
                session_id="office-runtime",
                turn_note={"last_mode": "chat", "open_loop": False},
                history=fake_history,
                kb=orchestrator.KnowledgeBase(),
                memory_module=_FakeMemoryModule(),
                settings=get_settings(),
                prior_turns=[],
                office_module=fake_office_module,
                is_confirmation_only=orchestrator._is_confirmation_only,
                route_envelope={
                    "action_surface": "office",
                    "endpoint": "office.send_email",
                    "arguments": {
                        "recipient": "client@example.com",
                        "subject": "Follow-up",
                        "body_text": "Here is the requested update.",
                    },
                    "confidence": 0.86,
                },
                event_emitter=emit,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action_surface"], "office")
        self.assertEqual(result["action"], "office_send_email")
        self.assertEqual(result["control_mode"], "critical")
        self.assertEqual(result["belief_summary"]["task_type"], "office_side_effect")
        self.assertEqual(result["belief_summary"]["primary_hypothesis"], "payload_complete")
        self.assertEqual(result["belief_summary"]["decision"]["recommended_action"], "ask_confirm")
        self.assertEqual(result["belief_summary"]["decision"]["reason"], "office_side_effect:payload_complete")
        self.assertEqual(result["belief_summary"]["hypotheses"][0]["label"], "payload_complete")
        office_observation = next(item for item in result["belief_summary"]["observations"] if item["source"] == "office_action")
        self.assertIn("status=needs_confirmation", office_observation["summary"])
        self.assertIn("payload_ready=true", office_observation["summary"])
        self.assertIn("recipient=client@example.com", office_observation["summary"])
        self.assertIn("belief_policy_summary", result)
        self.assertTrue(result["belief_policy_summary"]["aligned"])
        self.assertEqual(result["belief_policy_summary"]["runtime_action_family"], "ask_confirm")
        self.assertEqual(result["belief_policy_analytics"]["alignment_state"], "aligned")
        self.assertEqual(result["belief_policy_analytics"]["mismatch"], 0)
        saved_meta = fake_history.save.call_args_list[-1].kwargs["meta"]
        self.assertEqual(saved_meta["control_mode"], "critical")
        self.assertEqual(saved_meta["belief_summary"]["task_type"], "office_side_effect")
        self.assertEqual(saved_meta["belief_summary"]["decision"]["recommended_action"], "ask_confirm")
        self.assertTrue(any(item["source"] == "office_action" for item in saved_meta["belief_summary"]["observations"]))
        self.assertTrue(saved_meta["belief_policy_summary"]["aligned"])
        self.assertEqual(saved_meta["belief_policy_analytics"]["alignment_state"], "aligned")
        completed_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "turn_completed"]
        self.assertEqual(len(completed_events), 1)
        self.assertEqual(completed_events[0]["control_mode"], "critical")
        self.assertEqual(completed_events[0]["belief_summary"]["decision"]["recommended_action"], "ask_confirm")
        self.assertEqual(completed_events[0]["belief_policy_summary"]["runtime_action_family"], "ask_confirm")
        self.assertEqual(completed_events[0]["belief_policy_analytics"]["mismatch"], 0)
        policy_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "belief_policy_evaluated"]
        self.assertEqual(len(policy_events), 1)
        self.assertEqual(policy_events[0]["control_mode"], "critical")
        self.assertTrue(policy_events[0]["belief_policy_summary"]["aligned"])
        self.assertEqual(policy_events[0]["belief_policy_summary"]["runtime_action_family"], "ask_confirm")
        self.assertEqual(policy_events[0]["belief_policy_analytics"]["alignment_state"], "aligned")


if __name__ == "__main__":
    unittest.main()