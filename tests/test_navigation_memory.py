import shutil
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.memory.navigation import NavigationMemory


class NavigationMemoryTests(unittest.TestCase):
    def _make_memory(self) -> tuple:
        settings = get_settings()
        root = settings.tmp_dir / f"navigation_memory_{uuid.uuid4().hex}"
        storage_path = root / "destinations.json"
        memory = NavigationMemory(settings=settings, storage_path=storage_path)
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


if __name__ == "__main__":
    unittest.main()
