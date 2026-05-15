from __future__ import annotations

import unittest
import shutil
import uuid
from pathlib import Path
from unittest.mock import MagicMock

from ecosystem.domains.desktop_control.browser_agent.execution.playwright_adapter import (
    PlaywrightExecutionAdapter,
    playwright_available,
)
from ecosystem.domains.desktop_control.browser_agent.schemas.session_schema import BrowserDomainPolicy


class PlaywrightAdapterTests(unittest.TestCase):
    def make_workspace_dir(self, name: str) -> Path:
        root = Path("runtime") / "tmp" / "playwright_adapter_tests" / f"{name}-{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=False)
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        return root

    def test_playwright_available_is_boolean(self) -> None:
        self.assertIsInstance(playwright_available(), bool)

    def test_adapter_uses_injected_page(self) -> None:
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(page_factory=lambda: page)
        out = adapter.click_locator("text=Submit")
        page.click.assert_called_once_with("text=Submit")
        self.assertEqual(out["status"], "completed")

    def test_adapter_selects_option_with_injected_page(self) -> None:
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(page_factory=lambda: page)
        out = adapter.select_locator('select[name="country"]', "Vietnam")
        page.select_option.assert_called_once_with('select[name="country"]', value="Vietnam")
        self.assertEqual(out["status"], "completed")

    def test_adapter_requires_factory(self) -> None:
        adapter = PlaywrightExecutionAdapter()
        with self.assertRaises(RuntimeError):
            adapter.fill_locator("#x", "y")

    def test_adapter_lifecycle_uses_injected_page(self) -> None:
        page = MagicMock()
        page.url = "https://example.com"
        page.title.return_value = "Example"
        adapter = PlaywrightExecutionAdapter(page_factory=lambda: page)

        started = adapter.start()
        self.assertEqual(started["status"], "completed")
        self.assertTrue(adapter.started)
        self.assertEqual(adapter.current_page_info()["url"], "https://example.com")
        self.assertEqual(adapter.list_tabs()[0]["title"], "Example")

        stopped = adapter.stop()
        self.assertEqual(stopped["status"], "completed")
        self.assertFalse(adapter.started)

    def test_adapter_blocks_navigation_by_domain_policy(self) -> None:
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(
            page_factory=lambda: page,
            domain_policy=BrowserDomainPolicy(allowed_domains=["example.com"]),
        )
        out = adapter.navigate("https://evil.example.org")
        self.assertEqual(out["status"], "blocked")
        page.goto.assert_not_called()

    def test_adapter_navigates_allowed_domain(self) -> None:
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(
            page_factory=lambda: page,
            domain_policy=BrowserDomainPolicy(allowed_domains=["example.com"]),
        )
        out = adapter.navigate("https://docs.example.com")
        self.assertEqual(out["status"], "completed")
        page.goto.assert_called_once_with("https://docs.example.com", wait_until="domcontentloaded")

    def test_adapter_upload_requires_confirmation(self) -> None:
        root = self.make_workspace_dir("upload-confirmation")
        file_path = root / "report.pdf"
        file_path.write_text("ok", encoding="utf-8")
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(page_factory=lambda: page, file_access_allowed_roots=[root])

        out = adapter.upload_file('input[type="file"]', str(file_path), allowed_extensions=["pdf"])

        self.assertEqual(out["status"], "awaiting_confirmation")
        page.set_input_files.assert_not_called()

    def test_adapter_upload_blocks_outside_allowed_roots(self) -> None:
        allowed_root = self.make_workspace_dir("allowed-root")
        outside_root = self.make_workspace_dir("outside-root")
        file_path = outside_root / "report.pdf"
        file_path.write_text("ok", encoding="utf-8")
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(page_factory=lambda: page, file_access_allowed_roots=[allowed_root])

        out = adapter.upload_file('input[type="file"]', str(file_path), user_confirmed=True)

        self.assertEqual(out["status"], "blocked")
        self.assertEqual(out["evidence"]["reason"], "outside_allowed_roots")
        page.set_input_files.assert_not_called()

    def test_adapter_uploads_confirmed_allowed_file(self) -> None:
        root = self.make_workspace_dir("confirmed-upload")
        file_path = root / "report.pdf"
        file_path.write_text("ok", encoding="utf-8")
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(page_factory=lambda: page, file_access_allowed_roots=[root])

        out = adapter.upload_file(
            'input[type="file"]',
            str(file_path),
            allowed_extensions=["pdf"],
            user_confirmed=True,
        )

        self.assertEqual(out["status"], "completed")
        page.set_input_files.assert_called_once_with('input[type="file"]', str(file_path.resolve()))


if __name__ == "__main__":
    unittest.main()
