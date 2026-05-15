import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.kernel.intent import analyze_intent, resolve_turn_meaning


class IntentRouterTests(unittest.IsolatedAsyncioTestCase):
    async def test_analyze_intent_short_circuits_simple_chat_without_llm(self) -> None:
        client = Mock()
        client.generate = AsyncMock(return_value='{"mode":"chat"}')
        client.parse_json = Mock(return_value={})

        decision = await analyze_intent("hello", client=client)

        self.assertEqual(decision.mode, "chat")
        self.assertEqual(decision.answer_model, "fast")
        self.assertEqual(decision.complexity, "low")
        self.assertEqual(client.generate.await_count, 0)

    async def test_analyze_intent_short_circuits_dashboard_greeting_without_llm(self) -> None:
        client = Mock()
        client.generate = AsyncMock(return_value='{"mode":"chat"}')
        client.parse_json = Mock(return_value={})

        decision = await analyze_intent("Chao Javis, hom nay ban da san sang lam viec chua?", client=client)

        self.assertEqual(decision.mode, "chat")
        self.assertEqual(decision.intent, "general_chat")
        self.assertEqual(decision.answer_model, "fast")
        self.assertEqual(client.generate.await_count, 0)

    async def test_analyze_intent_short_circuits_failure_registry_diagnosis_without_llm(self) -> None:
        client = Mock()
        client.generate = AsyncMock(return_value='{"mode":"chat"}')
        client.parse_json = Mock(return_value={})

        decision = await analyze_intent(
            "He thong dang dinh tuyen sai. Hay chan doan va xem Failure Registry.",
            client=client,
        )

        self.assertEqual(decision.mode, "causal")
        self.assertEqual(decision.intent, "causal_analysis")
        self.assertEqual(decision.answer_model, "fast")
        self.assertEqual(client.generate.await_count, 0)

    async def test_analyze_intent_short_circuits_autonomy_cycle_without_llm(self) -> None:
        client = Mock()
        client.generate = AsyncMock(return_value='{"mode":"chat"}')
        client.parse_json = Mock(return_value={})

        decision = await analyze_intent(
            "execute: Hay trigger mot Autonomy Cycle ngay bay gio va bao cao chi tiet tung phase cho toi.",
            client=client,
        )

        self.assertEqual(decision.mode, "execute")
        self.assertEqual(decision.intent, "trigger_autonomy_cycle")
        self.assertTrue(decision.needs_execution)
        self.assertEqual(client.generate.await_count, 0)

    async def test_analyze_intent_short_circuits_live_news_request_without_llm(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        decision = await analyze_intent("hom nay co tin gi moi ve ai khong", client=client)

        self.assertEqual(decision.mode, "research")
        self.assertEqual(decision.intent, "search_ai_news_today")
        self.assertTrue(decision.needs_knowledge)
        self.assertEqual(client.generate.await_count, 0)

    async def test_analyze_intent_uses_short_router_timeout_and_default_keep_alive(self) -> None:
        client = Mock()
        client.generate = AsyncMock(return_value='{"mode":"chat"}')
        client.parse_json = Mock(
            return_value={
                "mode": "chat",
                "intent": "general_chat",
                "complexity": "medium",
                "needs_knowledge": False,
                "needs_execution": False,
                "refined_query": "compare local vs remote inference",
                "answer_model": "reasoning",
                "confidence": 0.8,
            }
        )

        decision = await analyze_intent("compare local vs remote inference", client=client)

        self.assertEqual(decision.intent, "general_chat")
        self.assertEqual(client.generate.await_count, 1)
        self.assertEqual(client.generate.await_args.kwargs["timeout"], 60)
        self.assertNotIn("keep_alive", client.generate.await_args.kwargs)

    async def test_analyze_intent_falls_back_when_router_generation_stalls(self) -> None:
        async def slow_generate(*args, **kwargs):
            await asyncio.sleep(1)
            return "{}"

        client = Mock()
        client.generate = AsyncMock(side_effect=slow_generate)
        client.parse_json = Mock(return_value={})

        with patch("ecosystem.kernel.intent.routing.INTENT_ROUTER_TIMEOUT_SECONDS", 0.01):
            decision = await analyze_intent("compare local and remote inference tradeoffs", client=client)

        self.assertEqual(decision.intent, "general_chat")
        self.assertGreaterEqual(client.generate.await_count, 1)

    async def test_resolve_turn_meaning_short_circuits_non_contextual_message(self) -> None:
        client = Mock()
        client.generate = AsyncMock()

        meaning = await resolve_turn_meaning("hay doc architecture.md", client=client, context="")

        self.assertEqual(meaning.meaning, "new_request")
        self.assertEqual(meaning.rewritten_message, "hay doc architecture.md")
        self.assertEqual(client.generate.await_count, 0)

    async def test_resolve_turn_meaning_falls_back_when_capsule_generation_stalls(self) -> None:
        async def slow_generate(*args, **kwargs):
            await asyncio.sleep(1)
            return "{}"

        client = Mock()
        client.generate = AsyncMock(side_effect=slow_generate)
        client.parse_json = Mock(return_value={})
        context = (
            "USER: hay test crawler moi trong LAB\n"
            "ASSISTANT: Toi se kiem tra crawler neu ban dong y."
        )

        with patch("ecosystem.kernel.context.context_capsule.CAPSULE_TIMEOUT_SECONDS", 0.01):
            meaning = await resolve_turn_meaning("ok maybe later", client=client, context=context)

        self.assertEqual(meaning.meaning, "ambiguous")
        self.assertGreaterEqual(client.generate.await_count, 1)

    async def test_resolve_turn_meaning_rewrites_continue_reply_from_context(self) -> None:
        client = Mock()
        client.generate = AsyncMock()
        context = (
            "USER: doc architecture.md va danh gia diem manh diem yeu\n"
            "ASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"
        )

        meaning = await resolve_turn_meaning("tiep di", client=client, context=context)

        self.assertEqual(meaning.meaning, "continue_previous_discussion")
        self.assertIn("Continue the previous task or discussion", meaning.rewritten_message)
        self.assertIn("doc architecture.md", meaning.rewritten_message)
        self.assertEqual(client.generate.await_count, 0)

    async def test_analyze_intent_uses_resolved_meaning_for_short_contextual_reply(self) -> None:
        client = Mock()
        client.generate = AsyncMock(
            return_value="""{
                "mode":"research",
                "intent":"ai_news_retrieval",
                "complexity":"medium",
                "needs_knowledge":true,
                "needs_execution":false,
                "refined_query":"Continue handling the user's request: hay tim tin tuc moi ve AI xem nao",
                "answer_model":"reasoning",
                "confidence":0.8
            }"""
        )
        client.parse_json = Mock(
            return_value={
                "mode": "research",
                "intent": "ai_news_retrieval",
                "complexity": "medium",
                "needs_knowledge": True,
                "needs_execution": False,
                "refined_query": "Continue handling the user's request: hay tim tin tuc moi ve AI xem nao",
                "answer_model": "reasoning",
                "confidence": 0.8,
            }
        )
        context = (
            "USER: hay tim tin tuc moi ve AI xem nao\n"
            "ASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?"
        )

        decision = await analyze_intent("co", client=client, context=context)

        self.assertEqual(decision.intent, "ai_news_retrieval")
        self.assertEqual(client.generate.await_count, 1)
        self.assertIn("Continue handling the user's request", client.generate.await_args.args[0])

    async def test_resolve_turn_meaning_maps_lab_confirmation_to_approval(self) -> None:
        client = Mock()
        client.generate = AsyncMock()
        context = (
            "USER: hay test crawler moi trong LAB\n"
            "ASSISTANT: Neu dong y minh se chay test crawler trong LAB."
        )

        meaning = await resolve_turn_meaning("ok ban lam di", client=client, context=context)

        self.assertEqual(meaning.meaning, "approve_previous_action")
        self.assertIn("pending action", meaning.rewritten_message.lower())
        self.assertEqual(client.generate.await_count, 0)


if __name__ == "__main__":
    unittest.main()
