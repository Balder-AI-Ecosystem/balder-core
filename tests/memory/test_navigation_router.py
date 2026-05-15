import unittest
from types import SimpleNamespace

from ecosystem.runtime.navigation_router import (
    _build_navigation_analysis_prompt,
    _build_navigation_browser_session_analysis_prompt,
)


class NavigationRouterPromptTests(unittest.TestCase):
    def test_browser_session_analysis_prompt_is_minimal_user_plus_context(self) -> None:
        read_request = SimpleNamespace(
            operation="analyze",
            target="https://hhpanda.st/",
            question="co phim nao moi hom nay ko",
            topic="movies",
            time_scope="today",
            scope="current_page",
            target_mode="current_page",
            response_mode="list_new_items",
        )
        tool_result = {
            "output": {
                "evidence": {
                    "target": "https://hhpanda.st/",
                    "summary": "Trang dang hien thi muc moi cap nhat.",
                    "visible_text": "Moi cap nhat. Lich cap nhat theo cac thu trong tuan.",
                    "key_points": ["Moi cap nhat"],
                    "page_hint": "HHPanda",
                }
            }
        }

        prompt = _build_navigation_browser_session_analysis_prompt(read_request, tool_result)

        self.assertIn("co phim nao moi hom nay ko", prompt)
        self.assertIn("https://hhpanda.st/", prompt)
        self.assertIn("Moi cap nhat", prompt)
        self.assertIn("(Chi dung thong tin trong doan tren.)", prompt)

    def test_fetch_analysis_prompt_web_search_is_minimal(self) -> None:
        read_request = SimpleNamespace(
            operation="analyze",
            title="ket qua tim kiem web",
            target="https://html.duckduckgo.com/html/?q=ai+agent",
            question="hom nay co tin gi moi ve ai agent khong",
            topic="ai_news",
            time_scope="today",
            scope="web_search",
            target_mode="web_search",
            response_mode="list_new_items",
        )
        tool_result = {
            "output": {
                "evidence": {
                    "title": "DuckDuckGo",
                    "source": "https://html.duckduckgo.com/html/?q=ai+agent",
                    "snippet": "Tin moi ve AI agent.",
                    "content_text": "AI agent launch. New release. Research update.",
                }
            }
        }

        prompt = _build_navigation_analysis_prompt(read_request, tool_result)

        self.assertIn("hom nay co tin gi moi ve ai agent khong", prompt)
        self.assertIn("html.duckduckgo.com", prompt)
        self.assertIn("AI agent launch", prompt)
        self.assertIn("(Chi dung thong tin trong doan tren.)", prompt)


if __name__ == "__main__":
    unittest.main()
