import unittest
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.kernel.intent import IntentDecision
from ecosystem.intelligence.self_model import SelfQueryDecision
from ecosystem.runtime.orchestrator import run_turn


class OrchestratorControlStageTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_holds_confirmation_without_pending_action(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ok ban lam di",
            answer_model="fast",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ok ban lam di"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("ok ban lam di")

        self.assertEqual(result["model"], "control_gate")
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "answer")
        self.assertIn("chua co hanh dong cu the nao dang cho xac nhan", result["content"])
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_executes_lab_for_pending_experiment_confirmation(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ok ban lam di",
            answer_model="fast",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {
                "role": "assistant",
                "content": "Neu dong y minh se chay test crawler trong LAB.",
                "meta": {
                    "pending_action": {
                        "summary": "chay test crawler trong LAB",
                        "control_mode": "experiment",
                        "intent": "lab_test",
                    }
                },
            }
        ]
        fake_history.get_recent.side_effect = [
            "ASSISTANT: Neu dong y minh se chay test crawler trong LAB.",
            "ASSISTANT: Neu dong y minh se chay test crawler trong LAB.\nUSER: ok ban lam di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator._run_lab_loop_traced",
                        new=AsyncMock(return_value="lab done"),
                    ) as run_lab:
                        result = await run_turn("ok ban lam di")

        self.assertEqual(result["control_mode"], "experiment")
        self.assertEqual(result["action"], "execute_in_lab")
        self.assertEqual(result["content"], "lab done")
        self.assertIn("belief_policy_summary", result)
        self.assertEqual(result["belief_policy_summary"]["runtime_action_family"], "continue")
        self.assertTrue(result["belief_policy_summary"]["aligned"])
        run_lab.assert_awaited_once()
        self.assertEqual(run_lab.await_args.args[0], "chay test crawler trong LAB")

    async def test_run_turn_executes_lab_for_direct_vietnamese_experiment_request(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="lab_test",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="hãy test crawler mới trong LAB",
            answer_model="reasoning",
            confidence=0.84,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hãy test crawler mới trong LAB"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator._run_lab_loop_traced",
                        new=AsyncMock(return_value="lab done"),
                    ) as run_lab:
                        result = await run_turn("hãy test crawler mới trong LAB")

        self.assertEqual(result["control_mode"], "experiment")
        self.assertEqual(result["action"], "execute_in_lab")
        run_lab.assert_awaited_once()

    async def test_run_turn_holds_direct_vietnamese_critical_request_for_confirmation(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="sửa orchestrator chính giúp tôi",
            answer_model="reasoning",
            confidence=0.72,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: sửa orchestrator chính giúp tôi"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("sửa orchestrator chính giúp tôi")

        self.assertEqual(result["control_mode"], "critical")
        self.assertEqual(result["action"], "confirm_required")
        self.assertIn("Hay xac nhan ro hanh dong can lam", result["content"])
        self.assertEqual(generate.await_count, 1)
        self.assertFalse(result["reasoning_advisory"]["used"])

    async def test_run_turn_keeps_critical_gate_when_deep_advisory_succeeds(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="sua orchestrator chinh giup toi",
            answer_model="reasoning",
            confidence=0.72,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: sua orchestrator chinh giup toi"]
        fake_history.save = Mock()

        advisory_json = (
            '{"summary":"kiem tra gate truoc khi sua runtime",'
            '"findings":["critical request must not execute directly"],'
            '"recommended_next_step":"ask for explicit scoped confirmation",'
            '"answer_style":"careful"}'
        )
        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value=advisory_json),
                    ) as generate:
                        result = await run_turn("sua orchestrator chinh giup toi")

        self.assertEqual(result["model"], "control_gate")
        self.assertEqual(result["control_mode"], "critical")
        self.assertEqual(result["action"], "confirm_required")
        self.assertTrue(result["reasoning_advisory"]["used"])
        self.assertIn("Phan tich bo sung", result["content"])
        self.assertIn("ask for explicit scoped confirmation", result["content"])
        self.assertEqual(generate.await_count, 1)


if __name__ == "__main__":
    unittest.main()