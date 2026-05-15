import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import ScreenshotVisionInspector


class ScreenshotVisionInspectorTests(unittest.TestCase):
    def test_inspect_text_returns_verified_payload(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"vision_inspector_{uuid.uuid4().hex}"
        image_path = root / "capture.png"
        try:
            root.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"fake-image")
            fake_client = Mock()
            fake_client.list_running_models.return_value = set()
            fake_client.unload_model.return_value = True
            fake_client.generate = AsyncMock(return_value='{"visible": true, "confidence": 0.91, "evidence": "text found", "summary": "ok"}')
            fake_client.parse_json.return_value = {
                "visible": True,
                "confidence": 0.91,
                "evidence": "text found",
                "summary": "ok",
            }
            inspector = ScreenshotVisionInspector(client=fake_client, model="gemma4:26b")

            result = inspector.inspect_text(
                image_path=image_path,
                expected_text="QZXCVB123",
                context="Fixture capture",
            )

            self.assertTrue(result["supported"])
            self.assertTrue(result["verified"])
            self.assertEqual(result["model"], "gemma4:26b")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_describe_screen_uses_exclusive_local_vision_slot(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"vision_inspector_{uuid.uuid4().hex}"
        image_path = root / "capture.png"
        try:
            root.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"fake-image")
            fake_client = Mock()
            fake_client.list_running_models.return_value = {"gemma4:26b-moe-iq3xs", "gemma4:e2b", "kimi-k2.5:cloud"}
            fake_client.unload_model.return_value = True
            fake_client.generate = AsyncMock(
                return_value='{"visible": true, "confidence": 0.88, "summary": "ok", "visible_text": "Example", "key_points": ["Example"], "page_hint": "Example"}'
            )
            fake_client.parse_json.return_value = {
                "visible": True,
                "confidence": 0.88,
                "summary": "ok",
                "visible_text": "Example",
                "key_points": ["Example"],
                "page_hint": "Example",
            }
            inspector = ScreenshotVisionInspector(
                client=fake_client,
                model="gemma4:e2b",
            )

            result = inspector.describe_screen(
                image_path=image_path,
                goal="Read this page",
                context="Fixture capture",
            )

            self.assertTrue(result["supported"])
            self.assertEqual(result["model"], "gemma4:e2b")
            fake_client.unload_model.assert_any_call("gemma4:26b-moe-iq3xs")
            fake_client.unload_model.assert_any_call("gemma4:e2b")
            self.assertEqual(fake_client.generate.await_args.kwargs["keep_alive"], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_describe_screen_caches_same_screenshot_and_prompt(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"vision_inspector_{uuid.uuid4().hex}"
        image_path = root / "capture.png"
        try:
            root.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"fake-image")
            fake_client = Mock()
            fake_client.list_running_models.return_value = set()
            fake_client.unload_model.return_value = True
            fake_client.generate = AsyncMock(
                return_value='{"visible": true, "confidence": 0.88, "summary": "ok", "visible_text": "Example", "key_points": ["Example"], "page_hint": "Example", "form_controls": ["Email input"], "safety_cues": ["none"], "validation_errors": []}'
            )
            fake_client.parse_json.return_value = {
                "visible": True,
                "confidence": 0.88,
                "summary": "ok",
                "visible_text": "Example",
                "key_points": ["Example"],
                "page_hint": "Example",
                "form_controls": ["Email input"],
                "safety_cues": ["none"],
                "validation_errors": [],
            }
            inspector = ScreenshotVisionInspector(client=fake_client, model="gemma4:26b-moe-iq3xs")

            first = inspector.describe_screen(image_path=image_path, goal="Read page", context="Fixture")
            second = inspector.describe_screen(image_path=image_path, goal="Read page", context="Fixture")

            self.assertEqual(first["form_controls"], ["Email input"])
            self.assertEqual(second["form_controls"], ["Email input"])
            self.assertEqual(fake_client.generate.await_count, 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
