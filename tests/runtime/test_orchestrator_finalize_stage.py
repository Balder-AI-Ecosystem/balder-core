import unittest
from contextlib import nullcontext
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.kernel.intent import IntentDecision
from ecosystem.intelligence.llm_serving import get_model_roles
from ecosystem.intelligence.self_model import SelfQueryDecision
from ecosystem.runtime.orchestrator import run_turn


class OrchestratorFinalizeStageTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_expands_short_contextual_reply_for_generation_and_retrieval(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="news_search",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="co",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "hay tim tin tuc moi ve AI xem nao"},
            {"role": "assistant", "content": "Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?",
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?\nUSER: co",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context") as build_context:
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]) as search:
                            with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                                result = await run_turn("co")

        self.assertEqual(result["model"], "grounding_guard")
        self.assertIn("khong co feed news real-time", result["content"])
        self.assertEqual(build_context.call_args.args[0], "hay tim tin tuc moi ve AI xem nao")
        self.assertEqual(search.call_args.args[0], "hay tim tin tuc moi ve AI xem nao")
        self.assertEqual(generate.await_count, 1)
        self.assertFalse(result["reasoning_advisory"]["used"])

    async def test_run_turn_expands_short_contextual_reply_for_intent_analysis(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="news_search",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="hay tim tin tuc moi ve AI xem nao",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "hay tim tin tuc moi ve AI xem nao"},
            {"role": "assistant", "content": "Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?",
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?\nUSER: co",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")):
                                result = await run_turn("co")

        self.assertEqual(result["intent"], "news_search")
        self.assertEqual(analyze.await_args.args[0], "co")
        self.assertIn("hay tim tin tuc moi ve AI xem nao", analyze.await_args.args[2])
        self.assertIn("Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?", analyze.await_args.args[2])

    async def test_run_turn_expands_continue_reply_for_intent_analysis(self) -> None:
        decision = IntentDecision(
            mode="plan",
            intent="continue_document_review",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="doc architecture.md va danh gia diem manh diem yeu",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
            {"role": "assistant", "content": "Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?",
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?\nUSER: tiep di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")):
                                result = await run_turn("tiep di")

        self.assertEqual(result["intent"], "continue_document_review")
        self.assertEqual(analyze.await_args.args[0], "tiep di")
        self.assertIn("doc architecture.md va danh gia diem manh diem yeu", analyze.await_args.args[2])
        self.assertIn("Ban muon toi tiep tuc khong?", analyze.await_args.args[2])

    async def test_run_turn_does_not_gate_continue_reply_without_pending_action(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="tiep di",
            answer_model="reasoning",
            confidence=0.7,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
            {"role": "assistant", "content": "Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?",
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?\nUSER: tiep di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                        result = await run_turn("tiep di")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(result["model"], get_model_roles()["reasoning"])
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "answer")
        self.assertIn("continue the previous discussion or action", generate.await_args.args[0].lower())

    async def test_run_turn_skips_graph_context_for_plain_research_answer(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="news_search",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="tin AI moi nhat",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hay tim tin tuc moi ve AI xem nao"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_preferred_site_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                    with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                            with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                                with patch("ecosystem.runtime.orchestrator._build_graph_context", return_value="graph context") as graph_ctx:
                                    with patch(
                                        "ecosystem.skills.execution_lab.ExecutionLabModule.execute_tool_action_async",
                                        new=AsyncMock(
                                            side_effect=[
                                                {"status": "completed", "detail": "Web search completed.", "output": {"evidence": {"query": "AI news today", "source": "duckduckgo", "primary_url": "https://duckduckgo.com/html/?q=AI+news+today", "search_urls": {"duckduckgo": "https://duckduckgo.com/html/?q=AI+news+today"}, "sources_available": ["duckduckgo"], "advisory": "Prepared web search URLs for AI news today."}}},
                                                {"status": "completed", "detail": "Crawled news source.", "output": {"evidence": {"url": "https://duckduckgo.com/html/?q=AI+news+today", "news_articles": [("https://example.com", "AI News Today")], "headlines": ["AI News Today"]}}},
                                                {"status": "completed", "detail": "Extracted article content.", "output": {"evidence": {"url": "https://example.com", "main_content": "AI News Today article summary."}}},
                                            ]
                                        ),
                                    ):
                                        with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                                            result = await run_turn("hay tim tin tuc moi ve AI xem nao")

        self.assertEqual(result["action"], "search_web_fresh_news")
        self.assertEqual(result["model"], "search_digest")
        self.assertEqual(graph_ctx.call_count, 0)
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_blocks_unverified_live_news_answer_without_local_evidence(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="search_ai_news_today",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="tin AI hom nay",
            answer_model="reasoning",
            confidence=0.86,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hom nay co tin gi moi ve ai khong"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_preferred_site_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                    with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value=""):
                            with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                                with patch(
                                    "ecosystem.skills.execution_lab.ExecutionLabModule.execute_tool_action_async",
                                    new=AsyncMock(
                                        side_effect=[
                                            {"status": "completed", "detail": "Web search completed.", "output": {"evidence": {"query": "AI news today", "source": "duckduckgo", "primary_url": "https://duckduckgo.com/html/?q=AI+news+today", "search_urls": {"duckduckgo": "https://duckduckgo.com/html/?q=AI+news+today"}, "sources_available": ["duckduckgo"], "advisory": "Prepared web search URLs for AI news today."}}},
                                            {"status": "completed", "detail": "Crawled news source.", "output": {"evidence": {"url": "https://duckduckgo.com/html/?q=AI+news+today", "news_articles": [("https://example.com", "AI News Today")], "headlines": ["AI News Today"]}}},
                                            {"status": "completed", "detail": "Extracted article content.", "output": {"evidence": {"url": "https://example.com", "main_content": "AI News Today article summary."}}},
                                        ]
                                    ),
                                ):
                                    with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                                        result = await run_turn("hom nay co tin gi moi ve ai khong")

        self.assertEqual(result["action"], "search_web_fresh_news")
        self.assertEqual(result["model"], "search_digest")
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_blocks_unverified_live_news_answer_even_when_generic_context_exists(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="search_ai_news_today",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="ban hay tim cho toi 5 tin moi ve ai trong hom nay",
            answer_model="reasoning",
            confidence=0.9,
        )
        self_query = SelfQueryDecision(activated=False, query_type="", claim_label="unknown_needs_inspection", confidence=0.0)
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ban hay tim cho toi 5 tin moi ve ai trong hom nay"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_preferred_site_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                    with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="generic ai context"):
                            with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                                with patch(
                                    "ecosystem.skills.execution_lab.ExecutionLabModule.execute_tool_action_async",
                                    new=AsyncMock(
                                        side_effect=[
                                            {"status": "completed", "detail": "Web search completed.", "output": {"evidence": {"query": "AI news today", "source": "duckduckgo", "primary_url": "https://duckduckgo.com/html/?q=AI+news+today", "search_urls": {"duckduckgo": "https://duckduckgo.com/html/?q=AI+news+today"}, "sources_available": ["duckduckgo"], "advisory": "Prepared web search URLs for AI news today."}}},
                                            {"status": "completed", "detail": "Crawled news source.", "output": {"evidence": {"url": "https://duckduckgo.com/html/?q=AI+news+today", "news_articles": [("https://example.com", "AI News Today")], "headlines": ["AI News Today"]}}},
                                            {"status": "completed", "detail": "Extracted article content.", "output": {"evidence": {"url": "https://example.com", "main_content": "AI News Today article summary."}}},
                                        ]
                                    ),
                                ):
                                    with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="stub response")) as generate:
                                        with patch("ecosystem.runtime.orchestrator.trace_scope", return_value=nullcontext({})):
                                            with patch("ecosystem.runtime.orchestrator.emit_event") as emit:
                                                result = await run_turn("ban hay tim cho toi 5 tin moi ve ai trong hom nay")

        self.assertEqual(result["action"], "search_web_fresh_news")
        self.assertEqual(result["model"], "search_digest")
        self.assertEqual(generate.await_count, 0)
        emitted_steps = [call.args[1].get("step") for call in emit.call_args_list if call.args and call.args[0] == "progress"]
        self.assertIn("WEB_SEARCH", emitted_steps)


if __name__ == "__main__":
    unittest.main()