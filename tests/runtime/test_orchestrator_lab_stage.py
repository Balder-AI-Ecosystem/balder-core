import unittest
from unittest.mock import Mock

from ecosystem.kernel.intent import IntentDecision
from ecosystem.runtime.turn_handler_surface_helpers import finalize_short_circuit_turn


class _FakeMemoryModule:
    def save_history_message(self, history, role: str, message: str, *, meta=None) -> None:
        history.save(role, message, meta=meta)

    def assess_grounding(self, kb, knowledge_hits, **kwargs):
        del kb, knowledge_hits, kwargs
        return {"mode": "grounded", "confidence": 1.0}

    def knowledge_conflict_score(self, kb) -> float:
        del kb
        return 0.0


class OrchestratorLabStageTests(unittest.TestCase):
    def test_finalize_short_circuit_turn_marks_lab_runtime_blocked_as_fail_closed(self) -> None:
        fake_history = Mock()
        fake_history.save = Mock()
        emit = Mock()

        result = finalize_short_circuit_turn(
            history=fake_history,
            kb=object(),
            memory_module=_FakeMemoryModule(),
            message="chay test crawler trong LAB",
            session_id="lab-runtime",
            turn_note={"last_mode": "chat", "open_loop": False},
            intent=IntentDecision(
                mode="execute",
                intent="lab_runtime_blocked",
                complexity="low",
                needs_knowledge=False,
                needs_execution=False,
                refined_query="chay test crawler trong LAB",
                answer_model="route_envelope",
                confidence=0.9,
            ),
            content="LAB runtime chua san sang.",
            model="route_envelope",
            action="lab_runtime_blocked",
            primary_lane="route",
            detail_key="lab_runtime",
            detail_value={"status": "blocked", "writable_lab_ready": False, "reason": "docker access denied"},
            result_sections={"lab_runtime": {"status": "blocked", "writable_lab_ready": False, "reason": "docker access denied"}},
            surface_metadata={
                "action_surface": "lab",
                "domain_bucket": "work",
                "handler_family": "lab_runtime",
                "entry_module": "route",
            },
            execution_failure_reason="lab_runtime_blocked",
            event_emitter=emit,
        )

        self.assertEqual(result["action"], "lab_runtime_blocked")
        self.assertEqual(result["control_mode"], "fail_closed")
        self.assertEqual(result["belief_summary"]["decision"]["recommended_action"], "fail_closed")
        lab_observation = next(item for item in result["belief_summary"]["observations"] if item["source"] == "lab_runtime")
        self.assertIn("writable_lab_ready=False", lab_observation["summary"])
        self.assertIn("reason=docker access denied", lab_observation["summary"])
        self.assertIn("belief_policy_summary", result)
        self.assertTrue(result["belief_policy_summary"]["aligned"])
        self.assertEqual(result["belief_policy_summary"]["runtime_action_family"], "fail_closed")
        self.assertEqual(result["belief_policy_analytics"]["alignment_state"], "aligned")
        self.assertEqual(result["belief_policy_analytics"]["confidence_bucket"], "medium")
        saved_meta = fake_history.save.call_args.kwargs["meta"]
        self.assertEqual(saved_meta["control_mode"], "fail_closed")
        self.assertEqual(saved_meta["belief_summary"]["decision"]["recommended_action"], "fail_closed")
        self.assertTrue(saved_meta["belief_policy_summary"]["aligned"])
        self.assertEqual(saved_meta["belief_policy_analytics"]["mismatch"], 0)
        completed_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "turn_completed"]
        self.assertEqual(len(completed_events), 1)
        self.assertEqual(completed_events[0]["control_mode"], "fail_closed")
        self.assertEqual(completed_events[0]["belief_summary"]["decision"]["recommended_action"], "fail_closed")
        self.assertEqual(completed_events[0]["belief_policy_summary"]["runtime_action_family"], "fail_closed")
        self.assertEqual(completed_events[0]["belief_policy_analytics"]["alignment_state"], "aligned")
        policy_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "belief_policy_evaluated"]
        self.assertEqual(len(policy_events), 1)
        self.assertEqual(policy_events[0]["control_mode"], "fail_closed")
        self.assertTrue(policy_events[0]["belief_policy_summary"]["aligned"])
        self.assertEqual(policy_events[0]["belief_policy_summary"]["runtime_action_family"], "fail_closed")
        self.assertEqual(policy_events[0]["belief_policy_analytics"]["mismatch"], 0)


if __name__ == "__main__":
    unittest.main()