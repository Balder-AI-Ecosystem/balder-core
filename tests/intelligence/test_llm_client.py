import unittest
import uuid
import shutil
from unittest.mock import AsyncMock, Mock, patch

import httpx

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import LLMClient


class LLMClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_gemma4_does_not_merge_system_prompt_without_json(self) -> None:
        client = LLMClient()
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"response": "ok"}
        async_client_cm = AsyncMock()
        async_client = async_client_cm.__aenter__.return_value
        async_client.post = AsyncMock(return_value=response)

        with patch("ecosystem.intelligence.llm_serving.client.httpx.AsyncClient", return_value=async_client_cm):
            await client.generate(
                "hello",
                model="gemma4:26b-moe-iq3xs",
                system_prompt="DO_NOT_PREFIX",
                json_format=False,
            )

        _, kwargs = async_client.post.await_args
        self.assertNotIn("[SYSTEM]", kwargs["json"]["prompt"])
        self.assertNotIn("DO_NOT_PREFIX", kwargs["json"]["prompt"])
        self.assertEqual(kwargs["json"]["prompt"], "hello")
        client.close()

    async def test_non_gemma_merges_system_prompt(self) -> None:
        client = LLMClient()
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"response": "ok"}
        async_client_cm = AsyncMock()
        async_client = async_client_cm.__aenter__.return_value
        async_client.post = AsyncMock(return_value=response)

        with patch("ecosystem.intelligence.llm_serving.client.httpx.AsyncClient", return_value=async_client_cm):
            await client.generate("hi", model="some-other:7b", system_prompt="SYS", json_format=False)

        _, kwargs = async_client.post.await_args
        self.assertIn("[SYSTEM]", kwargs["json"]["prompt"])
        self.assertIn("SYS", kwargs["json"]["prompt"])
        client.close()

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

        with patch("ecosystem.intelligence.llm_serving.client.httpx.AsyncClient", return_value=async_client_cm):
            with patch.object(client, "warmup_model", return_value=True) as warmup:
                with patch("ecosystem.intelligence.llm_serving.client.asyncio.sleep", new=AsyncMock()) as sleep:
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

            with patch("ecosystem.intelligence.llm_serving.client.httpx.AsyncClient", return_value=async_client_cm):
                result = await client.generate("inspect", model="gemma4:26b", images=[image_path], json_format=True)

            self.assertEqual(result, "{\"visible\": true}")
            _, kwargs = async_client.post.await_args
            self.assertIn("images", kwargs["json"])
            self.assertEqual(len(kwargs["json"]["images"]), 1)
        finally:
            client.close()
            shutil.rmtree(image_dir, ignore_errors=True)

    async def test_generate_merges_ollama_model_options(self) -> None:
        client = LLMClient()
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"response": "ok"}
        async_client_cm = AsyncMock()
        async_client = async_client_cm.__aenter__.return_value
        async_client.post = AsyncMock(return_value=response)

        with patch("ecosystem.intelligence.llm_serving.client.httpx.AsyncClient", return_value=async_client_cm):
            await client.generate("hi", model="gemma4:26b-moe-iq3xs", temperature=0.2)

        _, kwargs = async_client.post.await_args
        opts = kwargs["json"]["options"]
        self.assertEqual(opts["temperature"], 0.2)
        self.assertEqual(opts["num_ctx"], 4096)
        self.assertEqual(opts["num_batch"], 256)
        self.assertEqual(opts["num_gpu"], 1)
        self.assertEqual(opts["main_gpu"], 0)
        client.close()

    async def test_generate_falls_back_from_cloud_model_on_ollama_403(self) -> None:
        client = LLMClient()
        request = httpx.Request("POST", "http://127.0.0.1:11434/api/generate")
        forbidden = httpx.Response(403, request=request)
        error_response = Mock()
        error_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "forbidden",
            request=request,
            response=forbidden,
        )
        error_response_after_url_fallback = Mock()
        error_response_after_url_fallback.raise_for_status.side_effect = httpx.HTTPStatusError(
            "forbidden",
            request=request,
            response=forbidden,
        )
        ok_response = Mock()
        ok_response.raise_for_status.return_value = None
        ok_response.json.return_value = {"response": "fallback ok"}
        async_client_cm = AsyncMock()
        async_client = async_client_cm.__aenter__.return_value
        async_client.post = AsyncMock(side_effect=[error_response, error_response_after_url_fallback, ok_response])

        with patch("ecosystem.intelligence.llm_serving.client.httpx.AsyncClient", return_value=async_client_cm):
            result = await client.generate("hello", model="kimi-k2.5:cloud", system_prompt="SYS")

        self.assertEqual(result, "fallback ok")
        first_payload = async_client.post.await_args_list[0].kwargs["json"]
        second_payload = async_client.post.await_args_list[1].kwargs["json"]
        third_payload = async_client.post.await_args_list[2].kwargs["json"]
        self.assertEqual(first_payload["model"], "kimi-k2.5:cloud")
        self.assertEqual(second_payload["model"], "kimi-k2.5:cloud")
        self.assertEqual(third_payload["model"], "gemma4:26b-moe-iq3xs")
        self.assertNotIn("[SYSTEM]", third_payload["prompt"])
        self.assertEqual(client.last_model_used, "gemma4:26b-moe-iq3xs")
        client.close()


if __name__ == "__main__":
    unittest.main()
