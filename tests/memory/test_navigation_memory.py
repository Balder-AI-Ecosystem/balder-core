import shutil
import unittest
import uuid
import json

from ecosystem.config import get_settings
from ecosystem.domains.memory import NavigationMemory


class NavigationMemoryTests(unittest.TestCase):
    def _make_memory(self) -> tuple:
        settings = get_settings()
        root = settings.tmp_dir / f"navigation_memory_{uuid.uuid4().hex}"
        storage_path = root / "destinations.json"
        fake_settings = type(
            "FakeSettings",
            (),
            {
                "external_brain_dir": root / "external_brain",
                "tmp_dir": settings.tmp_dir,
            },
        )()
        memory = NavigationMemory(settings=fake_settings, storage_path=storage_path)
        return root, memory

    def test_parse_save_request_accepts_nho_giup_toi_link_nay(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_save_request("nhớ giúp tôi link này https://example.com/docs")

            self.assertIsNotNone(request)
            self.assertEqual(request.target, "https://example.com/docs")
            self.assertEqual(request.title, "example.com")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_save_request_accepts_luu_lai_trang_nay_with_alias_after_url(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_save_request(
                "lưu lại trang này https://example.com/docs tên là tài liệu design"
            )

            self.assertIsNotNone(request)
            self.assertEqual(request.title, "tài liệu design")
            self.assertEqual(request.aliases, ("tài liệu design",))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_save_request_accepts_ghi_nho_with_alias_before_url(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_save_request(
                "ghi nhớ link này tên là portal khách hàng https://portal.example.com/home"
            )

            self.assertIsNotNone(request)
            self.assertEqual(request.target, "https://portal.example.com/home")
            self.assertEqual(request.title, "portal khách hàng")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_preferred_site_save_request_accepts_natural_language(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_preferred_site_save_request(
                "uu tien facebook thuong dung la https://www.facebook.com/groups/ai-viet-nam"
            )
            self.assertIsNotNone(request)
            assert request is not None
            self.assertEqual(request.site_key, "facebook")
            self.assertEqual(request.target, "https://www.facebook.com/groups/ai-viet-nam")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_upsert_preferred_site_writes_preferences_file(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_preferred_site_save_request(
                "uu tien drive hay dung la https://drive.google.com/drive/u/0/my-drive"
            )
            assert request is not None
            result = memory.upsert_preferred_site(request)
            self.assertEqual(result.operation, "created")
            payload = json.loads(memory.preferences_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["preferred_sites"]["drive"], "https://drive.google.com/drive/u/0/my-drive")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_read_request_understands_soft_question_on_current_page(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_read_request(
                "co phim gi moi hom nay ko",
                default_title="HHPanda",
                default_target="https://hhpanda.st/",
                default_open_strategy="browser_session",
            )
            self.assertIsNotNone(request)
            assert request is not None
            self.assertEqual(request.operation, "analyze")
            self.assertEqual(request.target, "https://hhpanda.st/")
            self.assertEqual(request.open_strategy, "browser_session")
            self.assertEqual(request.question, "co phim gi moi hom nay ko")
            self.assertEqual(request.topic, "movies")
            self.assertEqual(request.time_scope, "today")
            self.assertEqual(request.scope, "current_page")
            self.assertEqual(request.target_mode, "current_page")
            self.assertEqual(request.response_mode, "list_new_items")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_read_request_builds_live_web_search_for_fresh_news_question(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_read_request("hom nay co tin gi moi ve ai agent khong")
            self.assertIsNotNone(request)
            assert request is not None
            self.assertEqual(request.operation, "analyze")
            self.assertEqual(request.open_strategy, "web_browser")
            self.assertIn("duckduckgo.com", request.target)
            self.assertIn("ai+agent", request.target)
            self.assertEqual(request.question, "hom nay co tin gi moi ve ai agent khong")
            self.assertEqual(request.topic, "ai_news")
            self.assertEqual(request.time_scope, "today")
            self.assertEqual(request.scope, "web_search")
            self.assertEqual(request.target_mode, "web_search")
            self.assertEqual(request.response_mode, "list_new_items")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_read_request_prefers_live_web_search_over_social_current_page_for_ai_news(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_read_request(
                "vay hom nay co tin tuc gi moi ve ai ko",
                default_title="Facebook",
                default_target="https://www.facebook.com/",
                default_open_strategy="browser_session",
            )
            self.assertIsNotNone(request)
            assert request is not None
            self.assertEqual(request.topic, "ai_news")
            self.assertEqual(request.scope, "web_search")
            self.assertEqual(request.target_mode, "web_search")
            self.assertIn("duckduckgo.com", request.target)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_read_request_understands_hot_group_question_as_live_search(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_read_request("group nao dang hot")
            self.assertIsNotNone(request)
            assert request is not None
            self.assertEqual(request.operation, "analyze")
            self.assertEqual(request.topic, "groups")
            self.assertEqual(request.time_scope, "trending")
            self.assertEqual(request.target_mode, "web_search")
            self.assertEqual(request.response_mode, "list_new_items")
            self.assertIn("duckduckgo.com", request.target)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_read_request_understands_latest_article_question_on_current_page(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_read_request(
                "bai nao moi nhat",
                default_title="Tech Blog",
                default_target="https://example.com/blog",
                default_open_strategy="browser_session",
            )
            self.assertIsNotNone(request)
            assert request is not None
            self.assertEqual(request.topic, "articles")
            self.assertEqual(request.time_scope, "latest")
            self.assertEqual(request.target_mode, "current_page")
            self.assertEqual(request.target, "https://example.com/blog")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_parse_read_request_does_not_swallow_plain_chat(self) -> None:
        root, memory = self._make_memory()
        try:
            request = memory.parse_read_request("ban thay cach nao tot hon khong")
            self.assertIsNone(request)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
