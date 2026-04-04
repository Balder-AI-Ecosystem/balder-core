import json
from typing import Any

import requests

from ecosystem.config.settings import get_settings


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.session = requests.Session()

    def generate(
        self,
        prompt: str,
        *,
        model: str,
        system_prompt: str = "",
        temperature: float = 0.2,
        json_format: bool = False,
        timeout: int = 180,
    ) -> str:
        payload: dict[str, Any] = {
            "model": model,
            "prompt": self._merge_prompt(system_prompt, prompt),
            "stream": False,
            "keep_alive": self.settings.model_keep_alive,
            "options": {
                "temperature": temperature,
                "num_ctx": self.settings.model_num_ctx,
            },
        }
        if json_format:
            payload["format"] = "json"

        response = self.session.post(
            self.settings.ollama_url,
            json=payload,
            timeout=(self.settings.ollama_connect_timeout, timeout),
        )
        response.raise_for_status()
        response.encoding = "utf-8"
        data = response.json()
        return data.get("response", "").strip()

    def server_available(self) -> bool:
        try:
            response = self.session.get(
                self._api_url("tags"),
                timeout=(self.settings.ollama_health_timeout, self.settings.ollama_health_timeout),
            )
            response.raise_for_status()
            return True
        except requests.RequestException:
            return False

    def list_running_models(self) -> set[str]:
        try:
            response = self.session.get(
                self._api_url("ps"),
                timeout=(self.settings.ollama_health_timeout, self.settings.ollama_health_timeout),
            )
            response.raise_for_status()
            data = response.json()
        except (requests.RequestException, ValueError):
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
            response = self.session.post(
                self.settings.ollama_url,
                json=payload,
                timeout=(self.settings.ollama_connect_timeout, self.settings.ollama_warmup_timeout),
            )
            response.raise_for_status()
            return True
        except requests.RequestException:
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
