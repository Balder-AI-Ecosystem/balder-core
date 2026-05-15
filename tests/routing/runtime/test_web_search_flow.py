import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.domains.web.web_crawler_adapter import WebCrawlerAdapter
from ecosystem.runtime.turn_handlers import (
    _build_search_tool_request,
    _extract_browser_lookup_mission_request,
    _extract_browser_report_mission_request,
    _handle_navigation_read_turn,
    _handle_search_turn,
    try_handle_navigation_turn,
)


class WebSearchToolRequestTests(unittest.TestCase):
    def test_build_search_tool_request_keeps_ai_news_in_news_lane(self) -> None:
        request = _build_search_tool_request("hey javis hom nay co tin gi moi ve ai ko")

        self.assertEqual(request.action, "search_news")
        self.assertEqual(request.parameters.get("source"), "techcrunch")
        self.assertEqual(request.target, "AI news today")

    def test_extract_browser_report_mission_request_parses_facebook_group_drive_flow(self) -> None:
        payload = _extract_browser_report_mission_request(
            "mo facebook tim group Multi-Agent Lab xong vao check thong tin roi vao drive tao report"
        )

        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertEqual(payload["platform"], "facebook")
        self.assertEqual(payload["subject"], "group multi-agent lab")
        self.assertTrue(payload["write_to_drive"])
        self.assertIn("Report", payload["report_title"])

    def test_extract_browser_lookup_mission_request_parses_facebook_group_lookup(self) -> None:
        payload = _extract_browser_lookup_mission_request(
            "vao facebook tim group Multi-Agent Lab va doc bai viet moi nhat cho toi"
        )

        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertEqual(payload["platform"], "facebook")
        self.assertEqual(payload["subject"], "group multi-agent lab")
        self.assertFalse(payload["write_to_drive"])
        self.assertIn("Lookup", payload["report_title"])


class WebSearchTurnHandlerTests(unittest.IsolatedAsyncioTestCase):
    async def test_route_envelope_skips_web_replanning_for_search_news(self) -> None:
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 1.0}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()

        execution_module = Mock()
        execution_module.execute_tool_action_async = AsyncMock(
            return_value={
                "status": "completed",
                "detail": "search complete",
                "output": {
                    "evidence": {
                        "query": "AI news today",
                        "search_url": "https://example.com/search",
                        "article_urls": ["https://example.com/article-1"],
                        "articles": [
                            {
                                "title": "AI headline",
                                "url": "https://example.com/article-1",
                                "summary": "AI summary",
                                "source": "Example",
                            }
                        ],
                    }
                },
            }
        )

        with patch(
            "ecosystem.runtime.turn_handlers.plan_web_route",
            side_effect=AssertionError("plan_web_route should not run when route_envelope is valid"),
        ), patch("ecosystem.runtime.turn_handlers.execute_browser_fetch_async", new=AsyncMock()), patch(
            "ecosystem.runtime.turn_handlers.execute_browser_session_tool_action_async", new=AsyncMock()
        ):
            result = await try_handle_navigation_turn(
                message="hom nay co tin gi ve AI",
                session_id="test-session",
                turn_note={},
                settings=SimpleNamespace(state_dir="", outputs_dir=""),
                memory_module=memory_module,
                execution_module=execution_module,
                client=Mock(settings=Mock(ollama_generation_timeout=30), generate=AsyncMock()),
                models={"fast": "fast-model", "reasoning": "reasoning-model"},
                kb=Mock(),
                history=Mock(),
                navigation_memory=Mock(),
                format_model_error=str,
                route_envelope={
                    "action_surface": "web",
                    "endpoint": "web.search.news",
                    "arguments": {"query": "AI news today"},
                    "confidence": 0.95,
                },
                event_emitter=lambda *_args, **_kwargs: None,
            )

        self.assertEqual(result["action_surface"], "web")
        self.assertIn("AI", result["content"])

    async def test_contract_only_mode_returns_none_when_web_route_envelope_missing(self) -> None:
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 1.0}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()

        with patch(
            "ecosystem.runtime.turn_handlers.plan_web_route",
            side_effect=AssertionError("plan_web_route should not run in contract-only mode"),
        ):
            result = await try_handle_navigation_turn(
                message="hom nay co tin gi ve AI",
                session_id="test-session",
                turn_note={},
                settings=SimpleNamespace(state_dir="", outputs_dir=""),
                memory_module=memory_module,
                execution_module=Mock(),
                client=Mock(settings=Mock(ollama_generation_timeout=30), generate=AsyncMock()),
                models={"fast": "fast-model", "reasoning": "reasoning-model"},
                kb=Mock(),
                history=Mock(),
                navigation_memory=Mock(),
                format_model_error=str,
                allow_route_replanning=False,
                event_emitter=lambda *_args, **_kwargs: None,
            )

        self.assertIsNone(result)

    async def test_target_url_read_fetch_failure_does_not_try_visual_fallback(self) -> None:
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock()
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 0.7}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()
        read_request = Mock()
        read_request.operation = "analyze"
        read_request.title = "Example"
        read_request.target = "https://example.com"
        read_request.open_strategy = "browser_fetch"
        read_request.question = "Read and summarize https://example.com for me."
        read_request.topic = "https://example.com"
        read_request.time_scope = "current"
        read_request.scope = "target"
        read_request.target_mode = "target"
        read_request.response_mode = "summary"

        from ecosystem.runtime import turn_handlers as turn_handlers_module

        with patch.object(
            turn_handlers_module,
            "execute_browser_fetch_async",
            new=AsyncMock(
                return_value={
                    "status": "failed",
                    "detail": "Browser fetch failed: connection refused",
                    "output": {"evidence": {}},
                }
            ),
        ) as fetch_mock:
            with patch.object(
                turn_handlers_module,
                "execute_browser_session_tool_action_async",
                new=AsyncMock(),
            ) as session_mock:
                result = await _handle_navigation_read_turn(
                    message="Read and summarize https://example.com for me.",
                    session_id="test-session",
                    turn_note={},
                    history=Mock(),
                    kb=Mock(),
                    memory_module=memory_module,
                    execution_module=Mock(),
                    client=client,
                    models={"fast": "fast-model", "reasoning": "reasoning-model"},
                    format_model_error=str,
                    navigation_read_request=read_request,
                    event_emitter=lambda *_args, **_kwargs: None,
                )

        fetch_mock.assert_awaited_once()
        session_mock.assert_not_awaited()
        client.generate.assert_not_awaited()
        self.assertEqual(result["model"], "browser_fetch")
        self.assertEqual(result["navigation_read"]["tool_status"], "failed")
        self.assertIsNone(result["navigation_read"]["browser_session_status"])
        self.assertIn("Doc noi dung that bai", result["content"])

    async def test_target_url_read_completed_fetch_does_not_call_model_synthesis(self) -> None:
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock()
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 0.7}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()
        read_request = Mock()
        read_request.operation = "analyze"
        read_request.title = "Example"
        read_request.target = "https://example.com"
        read_request.open_strategy = "browser_fetch"
        read_request.question = "Read and summarize https://example.com for me."
        read_request.topic = "https://example.com"
        read_request.time_scope = "current"
        read_request.scope = "target"
        read_request.target_mode = "target"
        read_request.response_mode = "summary"

        from ecosystem.runtime import turn_handlers as turn_handlers_module

        with patch.object(
            turn_handlers_module,
            "execute_browser_fetch_async",
            new=AsyncMock(
                return_value={
                    "status": "completed",
                    "detail": "Browser fetch completed.",
                    "output": {
                        "evidence": {
                            "title": "Example Domain",
                            "source": "https://example.com",
                            "snippet": "Example Domain. This domain is for use in illustrative examples.",
                        }
                    },
                }
            ),
        ):
            result = await _handle_navigation_read_turn(
                message="Read and summarize https://example.com for me.",
                session_id="test-session",
                turn_note={},
                history=Mock(),
                kb=Mock(),
                memory_module=memory_module,
                execution_module=Mock(),
                client=client,
                models={"fast": "fast-model", "reasoning": "reasoning-model"},
                format_model_error=str,
                navigation_read_request=read_request,
                event_emitter=lambda *_args, **_kwargs: None,
            )

        client.generate.assert_not_awaited()
        self.assertEqual(result["model"], "browser_fetch")
        self.assertEqual(result["navigation_read"]["tool_status"], "completed")
        self.assertIn("Example Domain", result["content"])

    async def test_handle_search_turn_builds_fast_digest_from_extracted_articles(self) -> None:
        execution_module = Mock()
        execution_module.execute_tool_action_async = AsyncMock(
            side_effect=[
                {
                    "status": "completed",
                    "detail": "Prepared source search.",
                    "output": {
                        "evidence": {
                            "query": "AI news today",
                            "source": "techcrunch",
                            "primary_url": "https://techcrunch.com/search/?q=AI+news+today",
                            "search_urls": {
                                "techcrunch": "https://techcrunch.com/search/?q=AI+news+today",
                            },
                            "sources_available": ["techcrunch"],
                            "advisory": "Prepared reputable news search URLs for 'AI news today'.",
                        }
                    },
                },
                {
                    "status": "completed",
                    "detail": "Crawled news source.",
                    "output": {
                        "evidence": {
                            "url": "https://techcrunch.com/search/?q=AI+news+today",
                            "headlines": [
                                "OpenAI ships new reasoning model",
                                "Anthropic expands design tooling",
                            ],
                            "news_articles": [
                                (
                                    "https://techcrunch.com/2026/04/19/openai-ships-new-reasoning-model/",
                                    "OpenAI ships new reasoning model",
                                ),
                                (
                                    "https://techcrunch.com/2026/04/19/anthropic-expands-design-tooling/",
                                    "Anthropic expands design tooling",
                                ),
                            ],
                        }
                    },
                },
                {
                    "status": "completed",
                    "detail": "Extracted content from article.",
                    "output": {
                        "evidence": {
                            "url": "https://techcrunch.com/2026/04/19/openai-ships-new-reasoning-model/",
                            "main_content": "Article body from trusted source one.",
                        }
                    },
                },
                {
                    "status": "completed",
                    "detail": "Extracted content from second article.",
                    "output": {
                        "evidence": {
                            "url": "https://techcrunch.com/2026/04/19/anthropic-expands-design-tooling/",
                            "main_content": "Article body from trusted source two.",
                        }
                    },
                },
            ]
        )
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock(return_value="stub synthesis")
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 0.9}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()

        from ecosystem.runtime import turn_handlers as turn_handlers_module

        original_runner = turn_handlers_module._execute_external_web_research_skill
        turn_handlers_module._execute_external_web_research_skill = Mock(return_value=None)
        try:
            result = await _handle_search_turn(
                message="hey javis hom nay co tin gi moi ve ai ko",
                session_id="test-session",
                turn_note={},
                history=Mock(),
                kb=Mock(),
                memory_module=memory_module,
                execution_module=execution_module,
                client=client,
                models={"fast": "gemma4:26b-moe-iq3xs"},
                format_model_error=str,
                event_emitter=lambda *_args, **_kwargs: None,
            )
        finally:
            turn_handlers_module._execute_external_web_research_skill = original_runner

        self.assertEqual(result["action"], "search_web_fresh_news")
        self.assertEqual(execution_module.execute_tool_action_async.await_count, 4)
        client.generate.assert_not_awaited()
        self.assertEqual(result["model"], "search_digest")
        self.assertIn("OpenAI ships new reasoning model", result["content"])
        self.assertIn("Anthropic expands design tooling", result["content"])
        self.assertIn("Article body from trusted source one.", result["content"])
        self.assertIn("https://techcrunch.com/2026/04/19/openai-ships-new-reasoning-model/", result["content"])
        self.assertEqual(len(result["web_search"]["articles"]), 2)

    async def test_handle_search_turn_prefers_external_web_research_skill_when_available(self) -> None:
        execution_module = Mock()
        execution_module.execute_tool_action_async = AsyncMock()
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock(return_value="stub synthesis")
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 0.9}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()

        payloads = [
            {
                "status": "completed",
                "detail": "Prepared source search.",
                "evidence": {
                    "query": "AI news today",
                    "source": "techcrunch",
                    "primary_url": "https://techcrunch.com/search/?q=AI+news+today",
                    "search_urls": {
                        "techcrunch": "https://techcrunch.com/search/?q=AI+news+today",
                    },
                    "sources_available": ["techcrunch"],
                    "advisory": "Prepared reputable news search URLs for 'AI news today'.",
                },
            },
            {
                "status": "completed",
                "detail": "Crawled news source.",
                "evidence": {
                    "url": "https://techcrunch.com/search/?q=AI+news+today",
                    "headlines": [
                        "OpenAI ships new reasoning model",
                        "Anthropic expands design tooling",
                    ],
                    "news_articles": [
                        (
                            "https://techcrunch.com/2026/04/19/openai-ships-new-reasoning-model/",
                            "OpenAI ships new reasoning model",
                        ),
                        (
                            "https://techcrunch.com/2026/04/19/anthropic-expands-design-tooling/",
                            "Anthropic expands design tooling",
                        ),
                    ],
                },
            },
            {
                "status": "completed",
                "detail": "Extracted content from article.",
                "evidence": {
                    "url": "https://techcrunch.com/2026/04/19/openai-ships-new-reasoning-model/",
                    "main_content": "Article body from trusted source one.",
                },
            },
            {
                "status": "completed",
                "detail": "Extracted content from second article.",
                "evidence": {
                    "url": "https://techcrunch.com/2026/04/19/anthropic-expands-design-tooling/",
                    "main_content": "Article body from trusted source two.",
                },
            },
        ]

        from ecosystem.runtime import turn_handlers as turn_handlers_module

        original_runner = turn_handlers_module._execute_external_web_research_skill
        turn_handlers_module._execute_external_web_research_skill = Mock(side_effect=payloads)
        try:
            result = await _handle_search_turn(
                message="hey javis hom nay co tin gi moi ve ai ko",
                session_id="test-session",
                turn_note={},
                history=Mock(),
                kb=Mock(),
                memory_module=memory_module,
                execution_module=execution_module,
                client=client,
                models={"fast": "gemma4:26b-moe-iq3xs"},
                format_model_error=str,
                event_emitter=lambda *_args, **_kwargs: None,
            )
        finally:
            turn_handlers_module._execute_external_web_research_skill = original_runner

        self.assertEqual(result["action"], "search_web_fresh_news")
        execution_module.execute_tool_action_async.assert_not_awaited()
        self.assertEqual(len(result["web_search"]["articles"]), 2)

    async def test_try_handle_navigation_turn_routes_browser_report_mission(self) -> None:
        execution_module = Mock()
        execution_module.tool_manager = Mock()
        execution_module.tool_manager.state_dir = Mock()
        execution_module.tool_manager.outputs_dir = Mock()
        execution_module.tool_manager.connectors_module = Mock()
        execution_module.execute_tool_action_async = AsyncMock(
            side_effect=[
                {
                    "status": "blocked",
                    "detail": "Could not locate a clickable target for `Group ABC`.",
                    "failure_category": "verification_failed",
                    "evidence": {"reason": "option_not_found"},
                },
                {
                    "status": "completed",
                    "detail": "Fetched matching search results for Group ABC.",
                    "evidence": {"source": "https://www.google.com/search?q=site%3Afacebook.com%2Fgroups+group+abc"},
                },
            ]
        )
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 0.9}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()
        memory_module.parse_navigation_save_request.return_value = None
        memory_module.parse_preferred_site_save_request.return_value = None
        navigation_memory = Mock()
        settings = Mock()
        settings.state_dir = "runtime/state"

        from ecosystem.runtime import turn_handlers as turn_handlers_module

        with patch.object(turn_handlers_module, "OfficeAssistantModule") as office_cls:
            office_instance = office_cls.return_value
            office_instance.compose_document.return_value = {
                "status": "completed",
                "detail": "Composed memo draft Group Abc Report. Saved report to Drive as group-abc-report.md.",
                "drive_write_status": "completed",
                "drive_file": {
                    "name": "group-abc-report.md",
                    "web_view_link": "https://drive.google.com/report-1",
                },
                "artifacts": [],
            }
            result = await try_handle_navigation_turn(
                message="mo facebook tim group abc xong check thong tin roi vao drive tao report",
                session_id="test-session",
                turn_note={},
                settings=settings,
                memory_module=memory_module,
                execution_module=execution_module,
                client=Mock(),
                models={"fast": "gemma4:26b-moe-iq3xs"},
                kb=Mock(),
                history=Mock(),
                navigation_memory=navigation_memory,
                format_model_error=str,
                event_emitter=lambda *_args, **_kwargs: None,
            )

        assert result is not None
        self.assertEqual(result["action"], "browser_report_mission")
        self.assertEqual(result["model"], "browser_mission")
        self.assertIn("Da tao report tren Drive", result["content"])
        self.assertEqual(result["browser_mission"]["attempt_count"], 2)

    async def test_try_handle_navigation_turn_routes_browser_lookup_mission(self) -> None:
        execution_module = Mock()
        execution_module.tool_manager = Mock()
        execution_module.tool_manager.state_dir = Mock()
        execution_module.tool_manager.outputs_dir = Mock()
        execution_module.tool_manager.connectors_module = Mock()
        execution_module.execute_tool_action_async = AsyncMock(
            return_value={
                "status": "completed",
                "detail": "Fetched matching search results for Group ABC.",
                "evidence": {"source": "https://www.facebook.com/search/groups?q=group+abc"},
            }
        )
        memory_module = Mock()
        memory_module.assess_grounding.return_value = {"mode": "tool", "confidence": 0.9}
        memory_module.knowledge_conflict_score.return_value = 0.0
        memory_module.save_history_message = Mock()
        settings = Mock()
        settings.state_dir = "runtime/state"

        from ecosystem.runtime import turn_handlers as turn_handlers_module

        with patch.object(turn_handlers_module, "OfficeAssistantModule") as office_cls:
            office_instance = office_cls.return_value
            office_instance.compose_document.return_value = {
                "status": "completed",
                "detail": "Composed memo draft Group Abc Lookup.",
                "drive_write_status": "disabled",
                "drive_file": {},
                "artifacts": [],
            }
            result = await try_handle_navigation_turn(
                message="vao facebook tim group abc va doc bai viet moi nhat cho toi",
                session_id="test-session",
                turn_note={},
                settings=settings,
                memory_module=memory_module,
                execution_module=execution_module,
                client=Mock(),
                models={"fast": "gemma4:26b-moe-iq3xs"},
                kb=Mock(),
                history=Mock(),
                navigation_memory=Mock(),
                format_model_error=str,
                event_emitter=lambda *_args, **_kwargs: None,
            )

        assert result is not None
        self.assertEqual(result["action"], "browser_report_mission")
        self.assertEqual(result["action_surface"], "web")
        self.assertEqual(result["browser_mission"]["status"], "completed")
        self.assertEqual(result["browser_mission"]["subject"], "group abc")
        self.assertEqual(result["browser_mission"]["report"]["drive_write_status"], "disabled")


class WebCrawlerAdapterTests(unittest.TestCase):
    def test_crawl_for_news_normalizes_relative_article_links(self) -> None:
        adapter = WebCrawlerAdapter()
        adapter._fetch_html = Mock(
            return_value=(
                "<html><body>"
                '<a href="./articles/CBMiS2h0dHBzOi8vZXhhbXBsZS5jb20vYWktYnJlYWt0aHJvdWdo">AI breakthrough lands in production today</a>'
                '<a href="./?hl=en-US&gl=US&ceid=US%3Aen">News</a>'
                '<a href="https://support.google.com/websearch">Help</a>'
                "</body></html>"
            )
        )

        result = adapter.execute(
            Mock(action="crawl_for_news", target="https://news.google.com/search?q=AI+news+today")
        )

        self.assertEqual(result["status"], "completed")
        news_articles = result["evidence"]["news_articles"]
        self.assertEqual(
            news_articles[0][0],
            "https://news.google.com/articles/CBMiS2h0dHBzOi8vZXhhbXBsZS5jb20vYWktYnJlYWt0aHJvdWdo",
        )
        self.assertEqual(news_articles[0][1], "AI breakthrough lands in production today")


if __name__ == "__main__":
    unittest.main()
