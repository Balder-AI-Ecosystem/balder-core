import unittest
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.kernel.intent import IntentDecision
from ecosystem.intelligence.llm_serving import get_model_roles
from ecosystem.intelligence.self_model import SelfQueryDecision
from ecosystem.runtime.orchestrator import run_turn


class OrchestratorSelfModelStageTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_short_circuits_direct_self_model_answer(self) -> None:
        self_query = SelfQueryDecision(
            activated=True,
            query_type="implementation_query",
            claim_label="verified_from_code",
            confidence=0.95,
            source_labels=["verified_from_code"],
            matched_items=["/chat", "apps/api.py"],
            facts=[{"artifact": "route", "path": "/chat", "methods": ["POST"], "handler": "chat", "owner_path": "apps/api.py", "line": 312}],
            context="[VERIFIED_FROM_CODE]\npath=/chat\nowner_path=apps/api.py",
        )
        analyze = AsyncMock()
        with patch("ecosystem.runtime.orchestrator.analyze_intent", new=analyze):
            with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                    result = await run_turn("route /chat nam o dau")

        self.assertEqual(result["model"], "self_model_direct")
        self.assertIn("apps/api.py:312", result["content"])
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(analyze.await_count, 0)

    async def test_run_turn_does_not_self_model_override_external_benchmark_task(self) -> None:
        decision = IntentDecision(mode="chat", intent="external_benchmark_task", complexity="high", needs_knowledge=False, needs_execution=False, refined_query="SWE-bench Verified external repo task", answer_model="reasoning", confidence=0.9)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: benchmark external repo"]
        fake_history.save = Mock()
        message = (
            "BENCHMARK_MODE: external_repo_task\n"
            "Standard benchmark smoke: SWE-bench Verified.\n"
            "Repository: astropy/astropy\n"
            "Instance: astropy__astropy-12907\n"
            "Issue:\n"
            "Modeling's separability_matrix fails for astropy/modeling/separable.py"
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="external benchmark response")) as generate:
                    result = await run_turn(message)

        self.assertEqual(result["content"], "external benchmark response")
        self.assertNotEqual(result["model"], "self_model_direct")
        self.assertIsNone(result["self_query_type"])
        self.assertEqual(analyze.await_count, 1)
        self.assertEqual(generate.await_count, 1)

    async def test_run_turn_terminal_benchmark_task_generates_text_without_critical_gate(self) -> None:
        decision = IntentDecision(mode="execute", intent="terminal_bench_task", complexity="low", needs_knowledge=False, needs_execution=False, refined_query="pwd && ls", answer_model="reasoning", confidence=0.9)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: terminal bench task"]
        fake_history.save = Mock()
        message = (
            "BENCHMARK_MODE: terminal_bench_task\n"
            "Terminal-Bench task adapter for JARVIS.\n"
            "You are acting inside a Terminal-Bench sandbox.\n"
            "Respond with the shell-oriented plan or command sequence needed for the task.\n\n"
            "[TASK]\nPrint the current working directory, then list files."
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="pwd\nls")) as generate:
                    result = await run_turn(message)

        self.assertEqual(result["content"], "pwd\nls")
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "answer")
        self.assertNotEqual(result["model"], "control_gate")
        self.assertEqual(generate.await_count, 1)

    async def test_run_turn_injects_documentation_self_model_context_into_prompt(self) -> None:
        self_query = SelfQueryDecision(
            activated=True,
            query_type="documentation_query",
            claim_label="verified_from_code",
            confidence=0.95,
            source_labels=["verified_from_code"],
            matched_items=["docs/ARCHITECTURE.md"],
            facts=[{"artifact": "documentation", "path": "docs/ARCHITECTURE.md", "excerpt": "# Architecture"}],
            context="[VERIFIED_FROM_CODE]\nartifact=documentation\npath=docs/ARCHITECTURE.md\nexists=true",
        )
        analyze = AsyncMock(return_value=IntentDecision(mode="plan", intent="document_review", complexity="medium", needs_knowledge=True, needs_execution=False, refined_query="docs/ARCHITECTURE.md", answer_model="reasoning", confidence=0.8))

        with patch("ecosystem.runtime.orchestrator.analyze_intent", new=analyze):
            with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                        with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                            result = await run_turn("doc architecture.md danh gia giup toi")

        self.assertEqual(result["content"], "stub response")
        prompt = generate.await_args.kwargs["system_prompt"]
        self.assertIn("[SELF_MODEL_CONTEXT]", prompt)
        self.assertIn("verified_from_code", prompt)
        self.assertIn("docs/ARCHITECTURE.md", prompt)
        self.assertEqual(analyze.await_count, 1)

    async def test_run_turn_prefers_fast_model_for_non_knowledge_chat(self) -> None:
        decision = IntentDecision(mode="chat", intent="general_chat", complexity="medium", needs_knowledge=False, needs_execution=False, refined_query="hello", answer_model="reasoning", confidence=0.6)
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hello"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                        result = await run_turn("hello")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(result["model"], get_model_roles()["fast"])
        self.assertEqual(generate.await_args.kwargs["model"], get_model_roles()["fast"])
        self.assertNotIn("keep_alive", generate.await_args.kwargs)

    async def test_run_turn_uses_reasoning_model_when_prior_chat_context_exists(self) -> None:
        decision = IntentDecision(mode="chat", intent="general_chat", complexity="low", needs_knowledge=False, needs_execution=False, refined_query="ok vay tiep di", answer_model="fast", confidence=0.8)
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = [
            "ASSISTANT: Da xong buoc prove-out.\nUSER: ok",
            "ASSISTANT: Da xong buoc prove-out.\nUSER: ok\nUSER: ok vay tiep di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                        result = await run_turn("ok vay tiep di")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(result["model"], get_model_roles()["reasoning"])
        self.assertEqual(generate.await_args.kwargs["model"], get_model_roles()["reasoning"])

    async def test_run_turn_does_not_let_documentation_self_query_override_intent(self) -> None:
        decision = IntentDecision(mode="plan", intent="document_review", complexity="medium", needs_knowledge=True, needs_execution=False, refined_query="docs/ARCHITECTURE.md", answer_model="reasoning", confidence=0.8)
        self_query = SelfQueryDecision(
            activated=True,
            query_type="documentation_query",
            claim_label="verified_from_code",
            confidence=0.92,
            source_labels=["verified_from_code"],
            matched_items=["docs/ARCHITECTURE.md"],
            facts=[{"artifact": "documentation", "path": "docs/ARCHITECTURE.md", "excerpt": "# Architecture"}],
            context="[SELF_MODEL_ROUTING]\nquery_type=documentation_query\n\n[VERIFIED_FROM_CODE]\nartifact=documentation\npath=docs/ARCHITECTURE.md\nexists=true",
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: doc architecture.md"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                                result = await run_turn("doc architecture.md danh gia giup toi")

        self.assertEqual(result["intent"], "document_review")
        self.assertEqual(analyze.await_count, 1)
        self.assertIn("[SELF_MODEL_CONTEXT]", generate.await_args.kwargs["system_prompt"])
        self.assertIn("docs/ARCHITECTURE.md", generate.await_args.kwargs["system_prompt"])

    async def test_run_turn_unknown_self_query_falls_back_to_intent_router(self) -> None:
        decision = IntentDecision(mode="chat", intent="self_reflection", complexity="medium", needs_knowledge=False, needs_execution=False, refined_query="ban co nhin thay ban than ban khong", answer_model="reasoning", confidence=0.8)
        self_query = SelfQueryDecision(activated=True, query_type="implementation_query", claim_label="unknown_needs_inspection", confidence=0.42, source_labels=["verified_from_code"], matched_items=[], facts=[], context="[UNKNOWN_NEEDS_INSPECTION]\ndetail=no match")
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ban co nhin thay ban than ban khong"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")):
                        result = await run_turn("ban co nhin thay ban than ban khong")

        self.assertEqual(result["intent"], "self_reflection")
        self.assertEqual(analyze.await_count, 1)

    async def test_run_turn_injects_self_understanding_context_for_identity_queries(self) -> None:
        decision = IntentDecision(mode="chat", intent="self_reflection", complexity="medium", needs_knowledge=False, needs_execution=False, refined_query="ban la ai va ban lam duoc gi", answer_model="reasoning", confidence=0.8)
        self_query = SelfQueryDecision(activated=False, query_type="non_self_query", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ban la ai va ban lam duoc gi"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.SelfProfileBuilder.render_context", return_value="[SELF_UNDERSTANDING_CONTEXT]\nidentity=jarvis\ncore_capabilities=chat_turn_orchestration"):
                        with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                            result = await run_turn("ban la ai va ban lam duoc gi")

        self.assertEqual(result["content"], "stub response")
        prompt = generate.await_args.kwargs["system_prompt"]
        self.assertIn("[SELF_MODEL_CONTEXT]", prompt)
        self.assertIn("[SELF_UNDERSTANDING_CONTEXT]", prompt)
        self.assertIn("core_capabilities=chat_turn_orchestration", prompt)

    async def test_run_turn_uses_deep_reasoning_advisory_metadata(self) -> None:
        decision = IntentDecision(mode="plan", intent="architecture_planning", complexity="high", needs_knowledge=False, needs_execution=False, refined_query="uu tien nang cap kien truc", answer_model="reasoning", confidence=0.82)
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: uu tien nang cap kien truc nao truoc"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(side_effect=['{"summary":"uu tien runtime safety","findings":["control gate must stay deterministic"],"recommended_next_step":"answer with tradeoffs","answer_style":"direct"}', "stub response"]),
                    ) as generate:
                        with patch("ecosystem.runtime.orchestrator.emit_event") as emit:
                            result = await run_turn("uu tien nang cap kien truc nao truoc")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(generate.await_count, 2)
        self.assertTrue(result["reasoning_escalation"]["should_escalate"])
        self.assertEqual(result["reasoning_escalation"]["reason"], "strategic_reasoning")
        self.assertTrue(result["reasoning_advisory"]["used"])
        self.assertEqual(result["reasoning_advisory"]["advisory"]["summary"], "uu tien runtime safety")
        response_prompt = generate.await_args.kwargs["system_prompt"]
        self.assertIn("[DEEP_REASONING_ADVISORY]", response_prompt)
        self.assertIn("control gate must stay deterministic", response_prompt)
        saved_meta = fake_history.save.call_args_list[-1].kwargs["meta"]
        self.assertTrue(saved_meta["reasoning_would_escalate"])
        self.assertTrue(saved_meta["reasoning_advisory_used"])
        self.assertIn("belief_summary", saved_meta)
        self.assertIn("belief_policy_summary", saved_meta)
        self.assertEqual(saved_meta["belief_summary"]["task_type"], "general_reasoning")
        self.assertEqual(saved_meta["belief_summary"]["hypotheses"][0]["label"], "architecture_planning")
        self.assertEqual(saved_meta["belief_summary"]["decision"]["reason"], "general_reasoning:architecture_planning")
        self.assertTrue(saved_meta["belief_policy_summary"]["aligned"])
        self.assertEqual(saved_meta["belief_policy_summary"]["runtime_action_family"], "continue")
        escalation_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "reasoning_escalation_scored"]
        self.assertEqual(len(escalation_events), 1)
        self.assertTrue(escalation_events[0]["reasoning_would_escalate"])
        self.assertTrue(escalation_events[0]["reasoning_advisory_used"])
        self.assertEqual(escalation_events[0]["belief_summary"]["task_type"], "general_reasoning")
        self.assertEqual(escalation_events[0]["belief_summary"]["decision"]["reason"], "general_reasoning:architecture_planning")
        policy_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "belief_policy_evaluated"]
        self.assertEqual(len(policy_events), 1)
        self.assertTrue(policy_events[0]["belief_policy_summary"]["aligned"])
        self.assertIn("belief_summary", result)
        self.assertIn("belief_policy_summary", result)
        self.assertEqual(result["belief_summary"]["primary_hypothesis"], "architecture_planning")
        self.assertTrue(result["belief_policy_summary"]["aligned"])
        self.assertEqual(result["belief_summary"]["hypotheses"][0]["label"], "architecture_planning")
        self.assertEqual(result["belief_summary"]["decision"]["recommended_action"], "continue")


if __name__ == "__main__":
    unittest.main()