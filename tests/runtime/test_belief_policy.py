import unittest

from ecosystem.runtime.belief_policy import evaluate_belief_policy, summarize_belief_policy_analytics


class BeliefPolicyTests(unittest.TestCase):
    def test_marks_alignment_when_runtime_confirms_pending_side_effect(self) -> None:
        summary = {
            "task_type": "office_side_effect",
            "decision": {"recommended_action": "ask_confirm", "confidence": 0.82},
        }

        result = evaluate_belief_policy(
            belief_summary=summary,
            control_mode="chat",
            pending_action={"status": "pending", "action": "send_email_confirmation"},
            action="office_send_email",
            action_surface="office",
        )

        self.assertTrue(result["aligned"])
        self.assertEqual(result["runtime_action_family"], "ask_confirm")
        self.assertEqual(result["reason"], "aligned:office_side_effect:ask_confirm")

    def test_marks_mismatch_when_belief_wants_confirm_but_runtime_continues(self) -> None:
        summary = {
            "task_type": "office_side_effect",
            "decision": {"recommended_action": "ask_confirm", "confidence": 0.76},
        }

        result = evaluate_belief_policy(
            belief_summary=summary,
            control_mode="chat",
            pending_action=None,
            action="answer",
            action_surface="general",
        )

        self.assertFalse(result["aligned"])
        self.assertEqual(result["runtime_action_family"], "continue")
        self.assertEqual(result["mismatch_kind"], "belief_ask_confirm_vs_runtime_continue")
        self.assertEqual(result["reason"], "mismatch:office_side_effect:belief=ask_confirm:runtime=continue")

        analytics = summarize_belief_policy_analytics(result)
        self.assertEqual(analytics["alignment_state"], "mismatch")
        self.assertEqual(analytics["mismatch"], 1)
        self.assertEqual(analytics["mismatch_kind"], "belief_ask_confirm_vs_runtime_continue")
        self.assertEqual(analytics["confidence_bucket"], "medium")

    def test_marks_alignment_when_web_runtime_fetches_more_sources(self) -> None:
        summary = {
            "task_type": "web_research",
            "decision": {"recommended_action": "fetch_more", "confidence": 0.81},
        }

        result = evaluate_belief_policy(
            belief_summary=summary,
            control_mode="chat",
            pending_action=None,
            action="search_web_fresh_news",
            action_surface="web",
        )

        self.assertTrue(result["aligned"])
        self.assertEqual(result["runtime_action_family"], "fetch_more")
        self.assertEqual(result["reason"], "aligned:web_research:fetch_more")

    def test_marks_fail_closed_mismatch_when_runtime_still_continues(self) -> None:
        summary = {
            "task_type": "lab",
            "decision": {"recommended_action": "fail_closed", "confidence": 0.84},
        }

        result = evaluate_belief_policy(
            belief_summary=summary,
            control_mode="experiment",
            pending_action=None,
            action="execute_in_lab",
            action_surface="lab",
        )

        self.assertFalse(result["aligned"])
        self.assertEqual(result["runtime_action_family"], "continue")
        self.assertEqual(result["mismatch_kind"], "belief_fail_closed_vs_runtime_continue")
        self.assertEqual(result["reason"], "mismatch:lab:belief=fail_closed:runtime=continue")

    def test_marks_alignment_when_lab_runtime_is_blocked_fail_closed(self) -> None:
        summary = {
            "task_type": "lab",
            "decision": {"recommended_action": "fail_closed", "confidence": 0.9},
        }

        result = evaluate_belief_policy(
            belief_summary=summary,
            control_mode="chat",
            pending_action=None,
            action="lab_runtime_blocked",
            action_surface="lab",
        )

        self.assertTrue(result["aligned"])
        self.assertEqual(result["runtime_action_family"], "fail_closed")
        self.assertEqual(result["reason"], "aligned:lab:fail_closed")


if __name__ == "__main__":
    unittest.main()