import unittest
import uuid
import shutil
from unittest.mock import AsyncMock, Mock, patch

import httpx

from ecosystem.config import get_settings
from ecosystem.llm.client import LLMClient


class LLMClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_generate_retries_once_after_http_error(self) -> None:
        client = LLMClient()
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"response": "Xin chao."}
        request = httpx.Request("POST", "http://localhost:11434/api/generate")
        connect_error = httpx.ConnectError("model down", request=request)

        async_client_cm = AsyncMock()
        async_client = async_client_cm.__aenter__.return_value
        async_client.post = AsyncMock(side_effect=[connect_error, response])

        with patch("ecosystem.llm.client.httpx.AsyncClient", return_value=async_client_cm):
            with patch.object(client, "warmup_model", return_value=True) as warmup:
                with patch("ecosystem.llm.client.asyncio.sleep", new=AsyncMock()) as sleep:
                    result = await client.generate("hello", model="gemma4:e2b")

        self.assertEqual(result, "Xin chao.")
        self.assertEqual(async_client.post.await_count, 2)
        warmup.assert_called_once_with("gemma4:e2b")
        sleep.assert_awaited_once()
        client.close()

    async def test_generate_encodes_images_for_multimodal_models(self) -> None:
        client = LLMClient()
        settings = get_settings()
        image_dir = settings.tmp_dir / f"llm_image_{uuid.uuid4().hex}"
        try:
            image_dir.mkdir(parents=True, exist_ok=True)
            image_path = image_dir / "fixture.png"
            image_path.write_bytes(b"fake-image")

            response = Mock()
            response.raise_for_status.return_value = None
            response.json.return_value = {"response": "{\"visible\": true}"}
            async_client_cm = AsyncMock()
            async_client = async_client_cm.__aenter__.return_value
            async_client.post = AsyncMock(return_value=response)

            with patch("ecosystem.llm.client.httpx.AsyncClient", return_value=async_client_cm):
                result = await client.generate("inspect", model="gemma4:26b", images=[image_path], json_format=True)

            self.assertEqual(result, "{\"visible\": true}")
            _, kwargs = async_client.post.await_args
            self.assertIn("images", kwargs["json"])
            self.assertEqual(len(kwargs["json"]["images"]), 1)
        finally:
            client.close()
            shutil.rmtree(image_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
