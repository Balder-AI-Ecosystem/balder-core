import asyncio
import base64
import json
from pathlib import Path
from typing import Any

import httpx

from ecosystem.config.settings import get_settings


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._sync_client = httpx.Client()

    def close(self) -> None:
        self._sync_client.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    async def generate(
        self,
        prompt: str,
        *,
        model: str,
        system_prompt: str = "",
        temperature: float = 0.2,
        json_format: bool = False,
        timeout: int = 180,
        keep_alive: str | int | None = None,
        images: list[str | Path] | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": model,
            "prompt": self._merge_prompt(system_prompt, prompt),
            "stream": False,
            "keep_alive": keep_alive if keep_alive is not None else self.settings.model_keep_alive,
            "options": {
                "temperature": temperature,
                "num_ctx": self.settings.model_num_ctx,
            },
        }
        if json_format:
            payload["format"] = "json"
        encoded_images = self._encode_images(images or [])
        if encoded_images:
            payload["images"] = encoded_images

        last_exc: httpx.HTTPError | None = None
        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in range(2):
                try:
                    response = await client.post(self.settings.ollama_url, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    return data.get("response", "").strip()
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt == 0:
                        self.warmup_model(model)
                        await asyncio.sleep(0.35)
                        continue
                    raise
        if last_exc is not None:
            raise last_exc
        return ""

    def server_available(self) -> bool:
        try:
            response = self._sync_client.get(
                self._api_url("tags"),
                timeout=httpx.Timeout(
                    connect=self.settings.ollama_health_timeout,
                    read=self.settings.ollama_health_timeout,
                    write=self.settings.ollama_health_timeout,
                    pool=self.settings.ollama_health_timeout,
                ),
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError:
            return False

    def list_running_models(self) -> set[str]:
        try:
            response = self._sync_client.get(
                self._api_url("ps"),
                timeout=httpx.Timeout(
                    connect=self.settings.ollama_health_timeout,
                    read=self.settings.ollama_health_timeout,
                    write=self.settings.ollama_health_timeout,
                    pool=self.settings.ollama_health_timeout,
                ),
            )
            response.raise_for_status()
            data = response.json()
        except (httpx.HTTPError, ValueError):
            return set()

        return {
            str(item.get("name"))
            for item in data.get("models", [])
            if item.get("name")
        }

    def warmup_model(self, model: str) -> bool:
        if not model:
            return False
        if model in self.list_running_models():
            return True

        payload: dict[str, Any] = {
            "model": model,
            "prompt": "ping",
            "stream": False,
            "keep_alive": self.settings.model_keep_alive,
            "options": {
                "temperature": 0.0,
                "num_ctx": min(self.settings.model_num_ctx, 2048),
                "num_predict": 1,
            },
        }
        try:
            response = self._sync_client.post(
                self.settings.ollama_url,
                json=payload,
                timeout=httpx.Timeout(
                    connect=self.settings.ollama_connect_timeout,
                    read=self.settings.ollama_warmup_timeout,
                    write=self.settings.ollama_warmup_timeout,
                    pool=self.settings.ollama_warmup_timeout,
                ),
            )
            response.raise_for_status()
            return True
        except httpx.HTTPError:
            return False

    def unload_model(self, model: str) -> bool:
        """Force Ollama to unload a model from VRAM by sending a request with keep_alive=0."""
        if not model:
            return False
        # To unload, we send a request to /api/generate with an empty prompt and keep_alive: 0
        payload: dict[str, Any] = {
            "model": model,
            "keep_alive": 0,
        }
        try:
            self._sync_client.post(
                self.settings.ollama_url,
                json=payload,
                timeout=httpx.Timeout(
                    connect=self.settings.ollama_connect_timeout,
                    read=5,
                    write=5,
                    pool=5,
                ),
            )
            return True
        except httpx.HTTPError:
            return False

    @staticmethod
    def parse_json(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        if cleaned.startswith("```json"):
            cleaned = cleaned[7:].strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()
        return json.loads(cleaned)

    @staticmethod
    def _merge_prompt(system_prompt: str, prompt: str) -> str:
        if not system_prompt:
            return prompt
        return f"[SYSTEM]\n{system_prompt}\n\n[USER]\n{prompt}"

    def _api_url(self, endpoint: str) -> str:
        root = self.settings.ollama_url.split("/api/", 1)[0].rstrip("/")
        return f"{root}/api/{endpoint.lstrip('/')}"

    @staticmethod
    def _encode_images(images: list[str | Path]) -> list[str]:
        encoded: list[str] = []
        for item in images:
            path = Path(item)
            encoded.append(base64.b64encode(path.read_bytes()).decode("ascii"))
        return encoded
