import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.kernel.intent import IntentDecision
from ecosystem.domains.memory import NavigationDestination, NavigationSaveRequest, NavigationSaveResult
from ecosystem.intelligence.self_model import SelfQueryDecision
from ecosystem.runtime.orchestrator import run_turn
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


class OrchestratorWebStageTests(unittest.IsolatedAsyncioTestCase):
    def test_finalize_short_circuit_turn_emits_web_belief_policy_events(self) -> None:
        fake_history = Mock()
        fake_history.save = Mock()
        emit = Mock()

        result = finalize_short_circuit_turn(
            history=fake_history,
            kb=object(),
            memory_module=_FakeMemoryModule(),
            message="hom nay co tin gi moi ve ai agent khong",
            session_id="web-runtime",
            turn_note={"last_mode": "chat", "open_loop": False},
            intent=IntentDecision(
                mode="research",
                intent="web_search_news",
                complexity="medium",
                needs_knowledge=True,
                needs_execution=True,
                refined_query="ai agent",
                answer_model="fast",
                confidence=0.88,
            ),
            content="Hom nay co mot so tin moi ve AI agent.",
            model="search_digest",
            action="search_web_fresh_news",
            primary_lane="tool",
            detail_key="web_search",
            detail_value={
                "query": "ai agent",
                "search_status": "completed",
                "article_count": 2,
                "primary_url": "https://html.duckduckgo.com/html/?q=ai+agent",
            },
            result_sections={
                "web_search": {
                    "search": {"status": "completed"},
                    "crawler": None,
                    "article": None,
                    "articles": [],
                }
            },
            surface_metadata={
                "action_surface": "web",
                "domain_bucket": "work",
                "handler_family": "web_navigation",
                "entry_module": "navigation_read",
            },
            event_emitter=emit,
        )

        self.assertEqual(result["action"], "search_web_fresh_news")
        self.assertEqual(result["belief_policy_summary"]["runtime_action_family"], "fetch_more")
        self.assertFalse(result["belief_policy_summary"]["aligned"])
        self.assertEqual(result["belief_policy_analytics"]["alignment_state"], "mismatch")
        self.assertEqual(result["belief_policy_analytics"]["mismatch"], 1)
        web_observation = _observation_for_source(result["belief_summary"], "web_search")
        self.assertIn("article_count=2", web_observation["summary"])
        self.assertIn("search_status=completed", web_observation["summary"])
        self.assertIn("crawler_status=unknown", web_observation["summary"])
        self.assertIn("article_status=unknown", web_observation["summary"])
        self.assertIn("source_count=unknown", web_observation["summary"])
        self.assertIn("primary_url=https://html.duckduckgo.com/html/?q=ai+agent", web_observation["summary"])
        saved_meta = fake_history.save.call_args.kwargs["meta"]
        self.assertEqual(saved_meta["belief_policy_summary"]["runtime_action_family"], "fetch_more")
        self.assertEqual(saved_meta["belief_policy_analytics"]["alignment_state"], "mismatch")
        self.assertEqual(_observation_for_source(saved_meta["belief_summary"], "web_search")["source"], "web_search")
        completed_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "turn_completed"]
        self.assertEqual(len(completed_events), 1)
        self.assertEqual(completed_events[0]["belief_policy_summary"]["runtime_action_family"], "fetch_more")
        self.assertEqual(completed_events[0]["belief_policy_analytics"]["mismatch"], 1)
        self.assertEqual(_observation_for_source(completed_events[0]["belief_summary"], "web_search")["source"], "web_search")
        policy_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "belief_policy_evaluated"]
        self.assertEqual(len(policy_events), 1)
        self.assertFalse(policy_events[0]["belief_policy_summary"]["aligned"])
        self.assertEqual(policy_events[0]["belief_policy_summary"]["runtime_action_family"], "fetch_more")
        self.assertEqual(policy_events[0]["belief_policy_analytics"]["mismatch_kind"], "belief_continue_vs_runtime_fetch_more")

    def test_finalize_short_circuit_turn_materializes_fetch_more_control_mode_for_empty_web_results(self) -> None:
        fake_history = Mock()
        fake_history.save = Mock()
        emit = Mock()

        result = finalize_short_circuit_turn(
            history=fake_history,
            kb=object(),
            memory_module=_FakeMemoryModule(),
            message="tim tin moi ve ai agent",
            session_id="web-fetch-more",
            turn_note={"last_mode": "chat", "open_loop": False},
            intent=IntentDecision(
                mode="research",
                intent="web_search_news",
                complexity="medium",
                needs_knowledge=True,
                needs_execution=True,
                refined_query="ai agent",
                answer_model="fast",
                confidence=0.88,
            ),
            content="Chua du evidence web de tong hop an toan.",
            model="search_digest",
            action="search_web_fresh_news",
            primary_lane="tool",
            detail_key="web_search",
            detail_value={
                "query": "ai agent",
                "search_status": "completed",
                "article_count": 0,
                "primary_url": "https://html.duckduckgo.com/html/?q=ai+agent",
            },
            result_sections={
                "web_search": {
                    "search": {"status": "completed"},
                    "crawler": None,
                    "article": None,
                    "articles": [],
                }
            },
            surface_metadata={
                "action_surface": "web",
                "domain_bucket": "work",
                "handler_family": "web_navigation",
                "entry_module": "navigation_read",
            },
            event_emitter=emit,
        )

        self.assertEqual(result["control_mode"], "fetch_more")
        self.assertEqual(result["belief_summary"]["decision"]["recommended_action"], "fetch_more")
        saved_meta = fake_history.save.call_args.kwargs["meta"]
        self.assertEqual(saved_meta["control_mode"], "fetch_more")
        completed_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "turn_completed"]
        self.assertEqual(len(completed_events), 1)
        self.assertEqual(completed_events[0]["control_mode"], "fetch_more")
        policy_events = [call.args[1] for call in emit.call_args_list if call.args and call.args[0] == "belief_policy_evaluated"]
        self.assertEqual(len(policy_events), 1)
        self.assertEqual(policy_events[0]["control_mode"], "fetch_more")

    async def test_run_turn_runtime_status_prompt_uses_live_demo_payload(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: kiem tra trang thai office assistant, desktop control, connectors va vision hien tai"]
        fake_history.save = Mock()
        live_demo_payload = {
            "office": {"status": "partial", "detail": "gmail=ready | drive=ready | calendar=blocked"},
            "desktop_control": {
                "browser_automation": {"status": "available"},
                "gui_broker": {"status": "running", "desktop_session_attached": True},
                "vision_observer": {"status": "available", "model": "gemma4:e2b"},
                "pending_confirmations": {"count": 1},
            },
            "connectors": {"google_workspace": {"overall_status": "partial"}},
        }

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch(
                "ecosystem.runtime.orchestrator.get_dashboard_live_demo_payload",
                return_value=live_demo_payload,
            ):
                result = await run_turn("JARVIS, kiem tra trang thai office assistant, desktop control, connectors va vision hien tai.")

        self.assertEqual(result["model"], "runtime_status")
        self.assertEqual(result["action"], "runtime_status_live_demo")
        self.assertIn("Office Assistant: partial", result["content"])
        self.assertIn("Vision: available | model=gemma4:e2b", result["content"])

    async def test_run_turn_prioritizes_file_url_desktop_action_before_office(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: open file:///D:/Autobot/static/desktop-control-fixture.html"]
        fake_history.save = Mock()
        decision = IntentDecision(
            mode="chat",
            intent="open_local_browser_file",
            complexity="low",
            needs_knowledge=False,
            needs_execution=True,
            refined_query="open file:///D:/Autobot/static/desktop-control-fixture.html",
            answer_model="fast",
            confidence=0.9,
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.try_handle_office_turn", new=AsyncMock(return_value={"content": "office"})) as office:
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                    with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=SelfQueryDecision(
                        activated=False,
                        query_type="",
                        claim_label="unknown_needs_inspection",
                        confidence=0.0,
                    )):
                        with patch(
                            "ecosystem.skills.execution_lab.ExecutionLabModule.execute_tool_action_async",
                            new=AsyncMock(return_value={
                                "status": "completed",
                                "detail": "Browser open request issued.",
                                "output": {"evidence": {"url": "file:///D:/Autobot/static/desktop-control-fixture.html"}},
                            }),
                        ):
                            result = await run_turn("open file:///D:/Autobot/static/desktop-control-fixture.html")

        self.assertEqual(office.await_count, 0)
        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["action"], "desktop_action")
        self.assertEqual(result["desktop_action"]["intent"], "open_browser_url")
        self.assertEqual(result["turn_kind"], "action")
        self.assertEqual(result["action_surface"], "desktop")
        self.assertEqual(result["domain_bucket"], "work")
        self.assertEqual(result["handler_family"], "desktop_work")

    async def test_run_turn_saves_navigation_destination_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: luu https://hhpanda.st/ la hhpanda"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = NavigationSaveRequest(
            title="hhpanda",
            target="https://hhpanda.st/",
            aliases=("hhpanda",),
        )
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.upsert_destination.return_value = NavigationSaveResult(
            operation="created",
            destination=NavigationDestination(
                id="hhpanda",
                type="web",
                title="hhpanda",
                aliases=("hhpanda",),
                target="https://hhpanda.st/",
                open_strategy="browser_session",
            ),
            path="runtime/data/external_brain/user/navigation/destinations.json",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.turn_handlers.execute_navigation_memory_skill_async",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.analyze_intent",
                        new=AsyncMock(return_value=IntentDecision(
                            mode="chat",
                            intent="general_chat",
                            complexity="low",
                            needs_knowledge=False,
                            needs_execution=False,
                            refined_query="unused",
                            answer_model="fast",
                            confidence=0.1,
                        )),
                    ) as analyze:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("luu https://hhpanda.st/ la hhpanda")

        self.assertEqual(result["model"], "navigation_memory")
        self.assertEqual(result["action"], "save_navigation_destination")
        self.assertEqual(result["navigation_memory"]["operation"], "created")
        self.assertEqual(result["navigation_memory"]["target"], "https://hhpanda.st/")
        self.assertIn("hhpanda.st", result["content"])
        self.assertEqual(analyze.await_count, 0)
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_saves_preferred_site_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = [
            "",
            "USER: uu tien facebook thuong dung la https://www.facebook.com/groups/ai-viet-nam",
        ]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_preferred_site_save_request.return_value = SimpleNamespace(
            site_key="facebook",
            target="https://www.facebook.com/groups/ai-viet-nam",
        )
        fake_navigation.upsert_preferred_site.return_value = SimpleNamespace(
            operation="created",
            site_key="facebook",
            target="https://www.facebook.com/groups/ai-viet-nam",
            path="runtime/data/external_brain/user/preferences/preferences.json",
        )
        fake_navigation.parse_interaction_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.turn_handlers.execute_navigation_memory_skill_async",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.analyze_intent",
                        new=AsyncMock(return_value=IntentDecision(
                            mode="chat",
                            intent="general_chat",
                            complexity="low",
                            needs_knowledge=False,
                            needs_execution=False,
                            refined_query="unused",
                            answer_model="fast",
                            confidence=0.1,
                        )),
                    ) as analyze:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("uu tien facebook thuong dung la https://www.facebook.com/groups/ai-viet-nam")

        self.assertEqual(result["model"], "navigation_memory")
        self.assertEqual(result["action"], "save_preferred_site")
        self.assertEqual(result["preferred_site"]["operation"], "created")
        self.assertEqual(result["preferred_site"]["site_key"], "facebook")
        self.assertIn("facebook", result["content"].lower())
        self.assertEqual(analyze.await_count, 0)
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_reads_navigation_destination_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: doc panda test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="read",
            title="HHPanda",
            target="https://hhpanda.st/",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_web_browser_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "completed",
                            "detail": "Browser fetch completed.",
                            "output": {
                                "evidence": {
                                    "source": "https://hhpanda.st/",
                                    "title": "HHPanda",
                                    "snippet": "Trang mau de test.",
                                    "content_text": "Trang mau de test noi dung day du.",
                                }
                            },
                        },
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("doc panda test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertEqual(result["navigation_read"]["operation"], "read")
        self.assertEqual(result["model"], "browser_fetch")
        self.assertIn("Trang mau de test", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_summarizes_navigation_destination_with_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: tom tat panda test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="summarize",
            title="HHPanda",
            target="https://hhpanda.st/",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_web_browser_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "completed",
                            "detail": "Browser fetch completed.",
                            "output": {
                                "evidence": {
                                    "source": "https://hhpanda.st/",
                                    "title": "HHPanda",
                                    "snippet": "Trang mau de test.",
                                    "content_text": "Noi dung day du cua trang de tom tat.",
                                }
                            },
                        },
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="Tom tat mau"),
                        ) as generate:
                            result = await run_turn("tom tat panda test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertEqual(result["navigation_read"]["operation"], "summarize")
        self.assertEqual(result["content"], "Tom tat mau")
        self.assertEqual(generate.await_count, 1)
        execute.assert_called_once()

    async def test_run_turn_uses_visual_fallback_when_fetch_fails(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: doc panda test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="read",
            title="HHPanda",
            target="https://hhpanda.st/",
            open_strategy="web_browser",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_web_browser_skill",
                    return_value=None,
                ), patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        side_effect=[
                            {
                                "status": "failed",
                                "detail": "Browser fetch failed: Forbidden",
                                "output": {},
                            },
                            {
                                "status": "completed",
                                "detail": "Browser session observation completed.",
                                "output": {
                                    "evidence": {
                                        "target": "https://hhpanda.st/",
                                        "summary": "Trang dang hien thi giao dien HHPanda.",
                                        "visible_text": "HHPanda home page.",
                                        "model": "vision-model",
                                    }
                                },
                            },
                        ],
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("doc panda test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertTrue(result["navigation_read"]["browser_session_used"])
        self.assertTrue(result["navigation_read"]["visual_fallback_used"])
        self.assertIn("HHPanda", result["content"])
        self.assertEqual(result["model"], "vision-model")
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(execute.call_count, 2)

    async def test_run_turn_summarizes_browser_session_destination_with_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: tom tat facebook test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="summarize",
            title="Facebook",
            target="https://www.facebook.com/test-page",
            open_strategy="browser_session",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "completed",
                            "detail": "Browser session observation completed.",
                            "output": {
                                "evidence": {
                                    "target": "https://www.facebook.com/test-page",
                                    "summary": "Trang Facebook cua test page dang hien thi.",
                                    "visible_text": "Facebook Test Page. About. Posts.",
                                    "key_points": ["Facebook Test Page", "Posts"],
                                    "page_hint": "Facebook",
                                    "model": "vision-model",
                                }
                            },
                        },
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="Tom tat tu browser session"),
                        ) as generate:
                            result = await run_turn("tom tat facebook test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertTrue(result["navigation_read"]["browser_session_used"])
        self.assertEqual(result["content"], "Tom tat tu browser session")
        self.assertEqual(generate.await_count, 1)
        execute.assert_called_once()

    async def test_run_turn_routes_soft_current_page_question_to_navigation_before_intent_analysis(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: co phim gi moi hom nay ko"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_preferred_site_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="analyze",
            title="HHPanda",
            target="https://hhpanda.st/",
            open_strategy="browser_session",
            question="co phim gi moi hom nay ko",
            topic="movies",
            time_scope="today",
            scope="current_page",
            target_mode="current_page",
            response_mode="list_new_items",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "completed",
                            "detail": "Browser session observation completed.",
                            "output": {
                                "evidence": {
                                    "target": "https://hhpanda.st/",
                                    "summary": "Trang HHPanda dang hien thi danh sach phim moi.",
                                    "visible_text": "Phim moi hom nay: A, B, C.",
                                    "key_points": ["A", "B", "C"],
                                    "page_hint": "HHPanda",
                                    "model": "vision-model",
                                }
                            },
                        },
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.analyze_intent",
                            new=AsyncMock(
                                return_value=IntentDecision(
                                    mode="research",
                                    intent="news_search",
                                    complexity="medium",
                                    needs_knowledge=True,
                                    needs_execution=False,
                                    refined_query="co phim gi moi hom nay ko",
                                    answer_model="reasoning",
                                    confidence=0.7,
                                )
                            ),
                        ) as analyze:
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="Hom nay dang hien thi cac phim moi: A, B, C."),
                            ) as generate:
                                result = await run_turn("co phim gi moi hom nay ko")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertEqual(result["navigation_read"]["operation"], "analyze")
        self.assertTrue(result["navigation_read"]["browser_session_used"])
        self.assertEqual(result["navigation_read"]["topic"], "movies")
        self.assertEqual(result["navigation_read"]["time_scope"], "today")
        self.assertEqual(result["navigation_read"]["target_mode"], "current_page")
        self.assertEqual(result["action_surface"], "web")
        self.assertEqual(result["domain_bucket"], "entertainment")
        self.assertEqual(result["content"], "Hom nay dang hien thi cac phim moi: A, B, C.")
        self.assertEqual(analyze.await_count, 0)
        self.assertEqual(generate.await_count, 1)
        execute.assert_called_once()

    async def test_run_turn_routes_live_news_question_to_web_search_before_intent_analysis(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hom nay co tin gi moi ve ai agent khong"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_preferred_site_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="analyze",
            title="ket qua tim kiem web",
            target="https://html.duckduckgo.com/html/?q=hom+nay+co+tin+gi+moi+ve+ai+agent+khong",
            open_strategy="web_browser",
            question="hom nay co tin gi moi ve ai agent khong",
            topic="ai_news",
            time_scope="today",
            scope="web_search",
            target_mode="web_search",
            response_mode="list_new_items",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.turn_handlers._execute_external_web_research_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.skills.execution_lab.ExecutionLabModule.execute_tool_action_async",
                        new=AsyncMock(
                            return_value={
                                "status": "completed",
                                "detail": "Web search completed.",
                                "output": {
                                    "evidence": {
                                        "primary_url": "https://html.duckduckgo.com/html/?q=ai+agent",
                                        "advisory": "Da tim kiem tin moi ve AI agent.",
                                        "sources_available": ["duckduckgo.com"],
                                        "content": "AI agent launch. New release. Research update.",
                                    }
                                },
                            }
                        ),
                    ):
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="Hom nay co mot so tin moi ve AI agent: cac mo hinh moi duoc ra mat va cap nhat nghien cuu."),
                        ):
                            result = await run_turn("hom nay co tin gi moi ve ai agent khong")

        self.assertEqual(result["action"], "search_web_fresh_news")
        self.assertEqual(result["intent"], "web_search_news")
        self.assertEqual(result["mode"], "research")
        self.assertEqual(result["domain_bucket"], "work")
        self.assertEqual(result["content"], "Hom nay co mot so tin moi ve AI agent: cac mo hinh moi duoc ra mat va cap nhat nghien cuu.")
        self.assertIn("belief_summary", result)
        self.assertEqual(result["belief_summary"]["task_type"], "web_research")
        self.assertEqual(result["belief_summary"]["primary_hypothesis"], "source_set_sufficient")
        self.assertEqual(result["belief_summary"]["hypotheses"][0]["label"], "source_set_sufficient")
        self.assertIn("belief_policy_summary", result)
        self.assertEqual(result["belief_policy_summary"]["runtime_action_family"], "fetch_more")
        self.assertTrue(result["belief_policy_summary"]["aligned"])
        saved_meta = fake_history.save.call_args_list[-1].kwargs["meta"]
        self.assertEqual(saved_meta["belief_summary"]["task_type"], "web_research")
        self.assertEqual(saved_meta["belief_summary"]["decision"]["reason"], "web_research:source_set_sufficient")
        self.assertEqual(saved_meta["belief_policy_summary"]["runtime_action_family"], "fetch_more")
        self.assertTrue(saved_meta["belief_policy_summary"]["aligned"])

    async def test_run_turn_executes_navigation_interaction_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: dien Email = demo@example.com tren facebook"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = SimpleNamespace(
            operation="fill",
            label="Email",
            value="demo@example.com",
            title="Facebook",
            target="https://www.facebook.com/",
            submit=False,
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "completed",
                            "detail": "GUI key sequence sent.",
                            "output": {
                                "evidence": {
                                    "window_title": "Facebook",
                                    "label": "Email",
                                    "value": "demo@example.com",
                                    "post_action": {
                                        "observed": True,
                                        "ui_changed": True,
                                        "summary": "O email da duoc dien.",
                                    },
                                }
                            },
                        },
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("dien Email = demo@example.com tren facebook")

        self.assertEqual(result["action"], "interact_navigation_destination")
        self.assertEqual(result["model"], "browser_session")
        self.assertEqual(result["navigation_interaction"]["operation"], "fill")
        self.assertEqual(result["navigation_interaction"]["label"], "Email")
        self.assertEqual(result["navigation_interaction"]["target"], "https://www.facebook.com/")
        self.assertTrue(result["navigation_interaction"]["post_action_observed"])
        self.assertTrue(result["navigation_interaction"]["ui_changed"])
        self.assertIn("Email", result["content"])
        self.assertIn("Giao dien da thay doi", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_executes_navigation_workflow_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo facebook roi dien Email = demo@example.com"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = (
            "mo facebook",
            "dien Email = demo@example.com",
        )
        fake_navigation.parse_interaction_request.side_effect = lambda clause, **_: (
            SimpleNamespace(
                operation="fill",
                label="Email",
                value="demo@example.com",
                title="",
                target=None,
                submit=False,
            )
            if clause == "dien Email = demo@example.com"
            else None
        )
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        side_effect=[
                            {
                                "status": "completed",
                                "detail": "Browser open completed.",
                                "output": {"evidence": {"url": "https://www.facebook.com"}},
                            },
                            {
                                "status": "completed",
                                "detail": "GUI key sequence sent.",
                                "output": {
                                    "evidence": {
                                        "window_title": "Facebook",
                                        "label": "Email",
                                        "value": "demo@example.com",
                                        "post_action": {
                                            "observed": True,
                                            "ui_changed": True,
                                        },
                                    }
                                },
                            },
                        ],
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("mo facebook roi dien Email = demo@example.com")

        self.assertEqual(result["action"], "navigation_workflow")
        self.assertEqual(result["model"], "navigation_workflow")
        self.assertEqual(result["navigation_workflow"]["step_count"], 2)
        self.assertEqual(result["navigation_workflow"]["completed_steps"], 2)
        self.assertIsNone(result["navigation_workflow"]["stopped_at_step"])
        self.assertEqual(result["navigation_workflow"]["steps"][0]["kind"], "desktop")
        self.assertEqual(result["navigation_workflow"]["steps"][1]["kind"], "interaction")
        self.assertIn("Da mo trinh duyet toi `https://www.facebook.com`.", result["content"])
        self.assertIn("Da dien truong `Email`", result["content"])
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(execute.call_count, 2)

    async def test_run_turn_stops_navigation_workflow_on_failed_interaction(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo facebook roi click Create new account"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = (
            "mo facebook",
            "click Create new account",
        )
        fake_navigation.parse_interaction_request.side_effect = lambda clause, **_: (
            SimpleNamespace(
                operation="click",
                label="Create new account",
                title="Facebook",
                target="https://www.facebook.com/",
            )
            if clause == "click Create new account"
            else None
        )
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        side_effect=[
                            {
                                "status": "completed",
                                "detail": "Browser open completed.",
                                "output": {"evidence": {"url": "https://www.facebook.com"}},
                            },
                            {
                                "status": "blocked",
                                "detail": "Could not find visible control.",
                                "output": {"evidence": {}},
                            },
                        ],
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="should not be used"),
                        ) as generate:
                            result = await run_turn("mo facebook roi click Create new account")

        self.assertEqual(result["action"], "navigation_workflow")
        self.assertEqual(result["navigation_workflow"]["step_count"], 2)
        self.assertEqual(result["navigation_workflow"]["completed_steps"], 1)
        self.assertEqual(result["navigation_workflow"]["stopped_at_step"], 2)
        self.assertEqual(result["navigation_workflow"]["status"], "blocked")
        self.assertIn("Workflow dung tai buoc 2.", result["content"])
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(execute.call_count, 2)

    async def test_run_turn_summarizes_navigation_workflow_read_step(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo facebook roi tom tat facebook"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = (
            "mo facebook",
            "tom tat facebook",
        )
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.side_effect = lambda clause, **_: (
            SimpleNamespace(
                operation="summarize",
                title="Facebook",
                target="https://www.facebook.com/",
                open_strategy="browser_session",
            )
            if clause == "tom tat facebook"
            else None
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.kernel.execution_handoff._execute_external_browser_session_skill",
                    return_value=None,
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        side_effect=[
                            {
                                "status": "completed",
                                "detail": "Browser open completed.",
                                "output": {"evidence": {"url": "https://www.facebook.com"}},
                            },
                            {
                                "status": "completed",
                                "detail": "Browser session observation completed.",
                                "output": {
                                    "evidence": {
                                        "target": "https://www.facebook.com/",
                                        "summary": "Trang Facebook dang hien thi giao dien feed.",
                                        "visible_text": "Facebook. News Feed.",
                                        "model": "vision-model",
                                    }
                                },
                            },
                        ],
                    ) as execute:
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="Tom tat workflow"),
                        ) as generate:
                            result = await run_turn("mo facebook roi tom tat facebook")

        self.assertEqual(result["action"], "navigation_workflow")
        self.assertEqual(result["navigation_workflow"]["step_count"], 2)
        self.assertEqual(result["navigation_workflow"]["completed_steps"], 2)
        self.assertEqual(result["navigation_workflow"]["steps"][1]["kind"], "read")
        self.assertTrue(result["navigation_workflow"]["steps"][1]["browser_session_used"])
        self.assertIn("Tom tat workflow", result["content"])
        self.assertEqual(generate.await_count, 1)
        self.assertEqual(execute.call_count, 2)


if __name__ == "__main__":
    unittest.main()


def _observation_for_source(belief_summary: dict, source: str) -> dict:
    return next(item for item in belief_summary["observations"] if item["source"] == source)