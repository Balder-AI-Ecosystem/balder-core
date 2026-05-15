import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from ecosystem.kernel.intent import IntentDecision
from ecosystem.runtime.kernel_stage_runner import run_analysis_and_reasoning_stage


class KernelStageRunnerTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_analysis_and_reasoning_stage_returns_stage_bundle(self) -> None:
        intent = IntentDecision(
            mode="plan",
            intent="architecture_planning",
            complexity="high",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="uu tien nang cap kien truc",
            answer_model="reasoning",
            confidence=0.9,
        )
        self_query = SimpleNamespace(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
        )
        desktop_plan = SimpleNamespace(matched=False, auto_execute=False, summary="")
        execution_module = SimpleNamespace(execute_tool_action_async=AsyncMock())
        analyze_intent_fn = AsyncMock(return_value=intent)
        run_deep_reasoning = AsyncMock(
            return_value={
                "used": True,
                "latency_ms": 210,
                "error": None,
                "advisory": {"summary": "uu tien tach kernel coordination"},
                "model": "reasoning-model",
            }
        )
        event_emitter = Mock()

        result = await run_analysis_and_reasoning_stage(
            message="uu tien nang cap kien truc nao truoc",
            prior_context="USER: audit kien truc",
            prior_turns=[{"role": "user", "content": "audit kien truc"}],
            self_query=self_query,
            direct_self_response=None,
            self_understanding_query=True,
            self_profile=SimpleNamespace(render_context=lambda: "self-understanding"),
            client=SimpleNamespace(),
            models={"reasoning": "reasoning-model", "fast": "fast-model"},
            desktop_plan=desktop_plan,
            surface_decision=SimpleNamespace(handler_family="chat"),
            execution_module=execution_module,
            analyze_intent_fn=analyze_intent_fn,
            normalize_for_match=lambda text: str(text).strip().lower(),
            self_query_should_override=lambda _: False,
            intent_from_self_query=lambda _message, _self_query: intent,
            normalize_control_decision=lambda **_kwargs: {
                "control_mode": "chat",
                "action": "answer",
                "execution_query": None,
                "response_override": None,
                "pending_action": None,
            },
            control_for_desktop_action=lambda control, _desktop_plan: control,
            build_desktop_action_tool_request=lambda _desktop_plan: None,
            should_escalate_reasoning=lambda **_kwargs: {
                "should_escalate": True,
                "reason": "strategic_reasoning",
                "priority": "high",
                "target_role": "planner_reasoner",
                "advisory_only": True,
            },
            effective_retrieval_query=lambda *_args: "retrieval-query",
            build_generation_message=lambda *_args: "generation-message",
            build_graph_context=lambda **_kwargs: "graph-context",
            build_reasoning_context_bundle=lambda **_kwargs: "reasoning-context",
            run_deep_reasoning=run_deep_reasoning,
            event_emitter=event_emitter,
        )

        self.assertEqual(result["intent"], intent)
        self.assertEqual(result["control"]["action"], "answer")
        self.assertEqual(result["flow_id"], "chat")
        self.assertEqual(result["retrieval_query"], "retrieval-query")
        self.assertEqual(result["generation_message"], "generation-message")
        self.assertEqual(result["self_understanding_context"], "self-understanding")
        self.assertEqual(result["graph_context"], "graph-context")
        self.assertTrue(result["reasoning_advisory"]["used"])
        analyze_intent_fn.assert_awaited_once()
        run_deep_reasoning.assert_awaited_once()
        execution_module.execute_tool_action_async.assert_not_awaited()
        progress_events = [
            call.args[1]
            for call in event_emitter.call_args_list
            if call.args and call.args[0] == "progress"
        ]
        self.assertTrue(any(event.get("step") == "ANALYSIS" for event in progress_events))

    async def test_desktop_plan_does_not_execute_outside_desktop_surface(self) -> None:
        intent = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="",
            answer_model="fast",
            confidence=0.7,
        )
        self_query = SimpleNamespace(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
        )
        desktop_plan = SimpleNamespace(matched=True, auto_execute=False, summary="open gmail")
        execution_module = SimpleNamespace(execute_tool_action_async=AsyncMock())

        result = await run_analysis_and_reasoning_stage(
            message="mo gmail roi click nut tiep tren trang web",
            prior_context="",
            prior_turns=[],
            self_query=self_query,
            direct_self_response=None,
            self_understanding_query=False,
            self_profile=SimpleNamespace(render_context=lambda: ""),
            client=SimpleNamespace(),
            models={"reasoning": "reasoning-model", "fast": "fast-model"},
            desktop_plan=desktop_plan,
            surface_decision=SimpleNamespace(action_surface="office", handler_family="office_email"),
            execution_module=execution_module,
            analyze_intent_fn=AsyncMock(return_value=intent),
            normalize_for_match=lambda text: str(text).strip().lower(),
            self_query_should_override=lambda _: False,
            intent_from_self_query=lambda _message, _self_query: intent,
            normalize_control_decision=lambda **_kwargs: {
                "control_mode": "chat",
                "action": "answer",
                "execution_query": None,
                "response_override": None,
                "pending_action": None,
            },
            control_for_desktop_action=lambda control, _desktop_plan: control,
            build_desktop_action_tool_request=lambda _desktop_plan: {"action": "open"},
            should_escalate_reasoning=lambda **_kwargs: {
                "should_escalate": False,
                "reason": "not_needed",
                "priority": "low",
                "target_role": "planner_reasoner",
                "advisory_only": True,
            },
            effective_retrieval_query=lambda *_args: "retrieval-query",
            build_generation_message=lambda *_args: "generation-message",
            build_graph_context=lambda **_kwargs: "",
            build_reasoning_context_bundle=lambda **_kwargs: "reasoning-context",
            run_deep_reasoning=AsyncMock(return_value={"used": False, "latency_ms": 0, "error": None, "advisory": None, "model": None}),
            event_emitter=Mock(),
        )

        self.assertIsNone(result["desktop_tool_result"])
        execution_module.execute_tool_action_async.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
