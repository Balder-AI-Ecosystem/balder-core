import shutil
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import BrowserDebugBridge


class BrowserDebugBridgeTests(unittest.TestCase):
    def test_label_variants_expand_common_vietnamese_ui_phrases(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_debug_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserDebugBridge(state_dir=state_dir, root_dir=root)

            variants = bridge._label_variants("Tao tai khoan moi")

            self.assertIn("Tao tai khoan moi", variants)
            self.assertIn("create new account", variants)
            self.assertIn("sign up", variants)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_find_page_target_ignores_unrelated_about_blank(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_debug_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserDebugBridge(state_dir=state_dir, root_dir=root)
            bridge._fetch_json = lambda *_args, **_kwargs: [  # type: ignore[method-assign]
                {
                    "id": "page-1",
                    "type": "page",
                    "title": "",
                    "url": "about:blank",
                    "webSocketDebuggerUrl": "ws://127.0.0.1/devtools/page/page-1",
                }
            ]

            matched = bridge._find_page_target(
                port=9222,
                target_url="https://www.facebook.com",
                title_hint="facebook",
            )

            self.assertIsNone(matched)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_find_page_target_waits_for_created_target_to_match_url_or_title(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_debug_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserDebugBridge(state_dir=state_dir, root_dir=root)
            bridge._fetch_json = lambda *_args, **_kwargs: [  # type: ignore[method-assign]
                {
                    "id": "created-target",
                    "type": "page",
                    "title": "",
                    "url": "about:blank",
                    "webSocketDebuggerUrl": "ws://127.0.0.1/devtools/page/created-target",
                },
                {
                    "id": "other-target",
                    "type": "page",
                    "title": "Example Domain",
                    "url": "https://example.com/",
                    "webSocketDebuggerUrl": "ws://127.0.0.1/devtools/page/other-target",
                },
            ]

            matched = bridge._find_page_target(
                port=9222,
                target_url="https://www.facebook.com",
                title_hint="facebook",
                target_id="created-target",
            )

            self.assertIsNone(matched)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_find_page_target_returns_matching_target_url(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_debug_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserDebugBridge(state_dir=state_dir, root_dir=root)
            bridge._fetch_json = lambda *_args, **_kwargs: [  # type: ignore[method-assign]
                {
                    "id": "page-1",
                    "type": "page",
                    "title": "Facebook",
                    "url": "https://www.facebook.com/",
                    "webSocketDebuggerUrl": "ws://127.0.0.1/devtools/page/page-1",
                },
                {
                    "id": "page-2",
                    "type": "page",
                    "title": "",
                    "url": "about:blank",
                    "webSocketDebuggerUrl": "ws://127.0.0.1/devtools/page/page-2",
                },
            ]

            matched = bridge._find_page_target(
                port=9222,
                target_url="https://www.facebook.com/",
                title_hint="facebook",
            )

            self.assertIsNotNone(matched)
            self.assertEqual(matched["id"], "page-1")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_click_text_blocks_ambiguous_dom_matches(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"browser_debug_{uuid.uuid4().hex}"
        state_dir = root / "state"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            bridge = BrowserDebugBridge(state_dir=state_dir, root_dir=root)
            bridge._ensure_page_target = lambda **_kwargs: {  # type: ignore[method-assign]
                "webSocketDebuggerUrl": "ws://127.0.0.1/devtools/page/page-1"
            }
            bridge._snapshot_target = lambda *_args, **_kwargs: {  # type: ignore[method-assign]
                "title": "Desktop Control Fixture",
                "url": "file:///fixture",
            }
            bridge._evaluate_target = lambda *_args, **_kwargs: {  # type: ignore[method-assign]
                "clicked": False,
                "reason": "ambiguous",
                "alternatives": ["continue-top", "continue-bottom"],
            }

            result = bridge.click_text(
                label="Continue",
                target_url="file:///fixture",
                title_hint="Desktop Control Fixture",
                timeout_seconds=5,
            )

            self.assertIsNotNone(result)
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["evidence"]["reason"], "ambiguous")
            self.assertEqual(result["evidence"]["alternatives"], ["continue-top", "continue-bottom"])
            self.assertEqual(result["evidence"]["safety_event"], "ambiguous_target")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
