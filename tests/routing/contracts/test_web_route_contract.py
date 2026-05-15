import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from ecosystem.runtime.web_route_contract import WebRouteEnvelope, plan_web_route


def _memory_module_stub() -> Mock:
    module = Mock()
    module.parse_navigation_save_request.return_value = None
    module.parse_preferred_site_save_request.return_value = None
    module.parse_navigation_workflow_clauses.return_value = None
    module.parse_navigation_interaction_request.return_value = None
    module.parse_navigation_read_request.return_value = None
    return module


def _legacy_web_baseline_endpoint(message: str) -> str:
    normalized = " ".join(str(message or "").strip().lower().split())
    search_markers = (
        "tin moi",
        "tin mới",
        "tin gi",
        "tin gì",
        "co tin",
        "có tin",
        "hom nay",
        "hôm nay",
        "cap nhat",
        "cập nhật",
        "news",
        "latest",
        "search",
    )
    if any(marker in normalized for marker in search_markers):
        return "web.search.news"
    return "web.read.target"


class WebRouteContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_plan_web_route_returns_search_endpoint_from_llm_json(self) -> None:
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock(return_value='{"endpoint":"web.search.news","goal":"search_fresh_news","subject":"AI","time_scope":"today","response_mode":"list_new_items","requires_execution":true,"arguments":{"query":"AI news today","preferred_source":"duckduckgo"},"confidence":0.94}')
        client.parse_json = Mock(return_value={
            "endpoint": "web.search.news",
            "goal": "search_fresh_news",
            "subject": "AI",
            "time_scope": "today",
            "response_mode": "list_new_items",
            "requires_execution": True,
            "arguments": {"query": "AI news today", "preferred_source": "duckduckgo"},
            "confidence": 0.94,
        })

        route = await plan_web_route(
            message="hey javis hôm nay có tin gì về ai ko",
            client=client,
            models={"fast": "gemma4:26b-moe-iq3xs"},
            browser_context={"title": "", "target": "", "open_strategy": "browser_session"},
            memory_module=_memory_module_stub(),
            navigation_memory=Mock(),
        )

        self.assertEqual(route.endpoint, "web.search.news")
        self.assertEqual(route.arguments.get("query"), "AI news today")
        self.assertEqual(route.planner_model, "gemma4:26b-moe-iq3xs")

    async def test_plan_web_route_returns_current_page_endpoint_from_llm_json(self) -> None:
        memory_module = _memory_module_stub()
        memory_module.parse_navigation_read_request.return_value = SimpleNamespace(
            operation="analyze",
            title="HHPanda",
            target="https://hhpanda.st/",
            question="co phim gi moi hom nay ko",
            topic="movies",
            time_scope="today",
            scope="current_page",
            target_mode="current_page",
            response_mode="list_new_items",
        )
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock(return_value='{"endpoint":"web.read.current_page","goal":"read_current_page","subject":"movies","time_scope":"today","response_mode":"list_new_items","requires_execution":true,"arguments":{},"confidence":0.91}')
        client.parse_json = Mock(return_value={
            "endpoint": "web.read.current_page",
            "goal": "read_current_page",
            "subject": "movies",
            "time_scope": "today",
            "response_mode": "list_new_items",
            "requires_execution": True,
            "arguments": {},
            "confidence": 0.91,
        })

        route = await plan_web_route(
            message="co phim gi moi hom nay ko",
            client=client,
            models={"fast": "gemma4:26b-moe-iq3xs"},
            browser_context={"title": "HHPanda", "target": "https://hhpanda.st/", "open_strategy": "browser_session"},
            memory_module=memory_module,
            navigation_memory=Mock(),
        )

        self.assertEqual(route.endpoint, "web.read.current_page")
        self.assertEqual(route.subject, "movies")

    async def test_route_contract_beats_legacy_baseline_on_mangled_live_news_prompt(self) -> None:
        message = "hey javis h?m nay c? tin g? v? ai ko"
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock(return_value='{"endpoint":"web.search.news","goal":"search_fresh_news","subject":"AI","time_scope":"today","response_mode":"list_new_items","requires_execution":true,"arguments":{"query":"AI news today"},"confidence":0.88}')
        client.parse_json = Mock(return_value={
            "endpoint": "web.search.news",
            "goal": "search_fresh_news",
            "subject": "AI",
            "time_scope": "today",
            "response_mode": "list_new_items",
            "requires_execution": True,
            "arguments": {"query": "AI news today"},
            "confidence": 0.88,
        })

        route = await plan_web_route(
            message=message,
            client=client,
            models={"fast": "gemma4:26b-moe-iq3xs"},
            browser_context={"title": "", "target": "", "open_strategy": "browser_session"},
            memory_module=_memory_module_stub(),
            navigation_memory=Mock(),
        )

        self.assertEqual(_legacy_web_baseline_endpoint(message), "web.read.target")
        self.assertEqual(route.endpoint, "web.search.news")

    async def test_route_contract_beats_legacy_baseline_on_soft_current_page_question(self) -> None:
        message = "co phim gi moi hom nay ko"
        memory_module = _memory_module_stub()
        memory_module.parse_navigation_read_request.return_value = SimpleNamespace(
            operation="analyze",
            title="HHPanda",
            target="https://hhpanda.st/",
            question=message,
            topic="movies",
            time_scope="today",
            scope="current_page",
            target_mode="current_page",
            response_mode="list_new_items",
        )
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock(return_value='{"endpoint":"web.read.current_page","goal":"read_current_page","subject":"movies","time_scope":"today","response_mode":"list_new_items","requires_execution":true,"arguments":{},"confidence":0.9}')
        client.parse_json = Mock(return_value={
            "endpoint": "web.read.current_page",
            "goal": "read_current_page",
            "subject": "movies",
            "time_scope": "today",
            "response_mode": "list_new_items",
            "requires_execution": True,
            "arguments": {},
            "confidence": 0.9,
        })

        route = await plan_web_route(
            message=message,
            client=client,
            models={"fast": "gemma4:26b-moe-iq3xs"},
            browser_context={"title": "HHPanda", "target": "https://hhpanda.st/", "open_strategy": "browser_session"},
            memory_module=memory_module,
            navigation_memory=Mock(),
        )

        self.assertEqual(_legacy_web_baseline_endpoint(message), "web.search.news")
        self.assertEqual(route.endpoint, "web.read.current_page")

    async def test_social_lookup_prompt_does_not_collapse_into_news_search(self) -> None:
        message = "vao facebook tim group abc va doc bai viet moi nhat cho toi"
        client = Mock()
        client.settings = Mock(ollama_generation_timeout=30)
        client.generate = AsyncMock()
        client.parse_json = Mock()

        route = await plan_web_route(
            message=message,
            client=client,
            models={"fast": "gemma4:26b-moe-iq3xs"},
            browser_context={"title": "", "target": "", "open_strategy": "browser_session"},
            memory_module=_memory_module_stub(),
            navigation_memory=Mock(),
        )

        self.assertEqual(route.endpoint, "web.read.target")
        self.assertEqual(route.goal, "social_lookup")
        client.generate.assert_not_awaited()


class WebRouteEnvelopeShapeTests(unittest.TestCase):
    def test_route_envelope_to_dict(self) -> None:
        route = WebRouteEnvelope(
            endpoint="web.search.news",
            goal="search_fresh_news",
            subject="AI",
            time_scope="today",
            response_mode="list_new_items",
            requires_execution=True,
            arguments={"query": "AI news today"},
            confidence=0.92,
            planner_model="gemma4:26b-moe-iq3xs",
        )

        self.assertEqual(
            route.to_dict()["endpoint"],
            "web.search.news",
        )
