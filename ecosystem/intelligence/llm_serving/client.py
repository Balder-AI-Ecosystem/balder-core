import asyncio
import base64
import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from typing import Any

import httpx

from ecosystem.config.settings import get_settings
from ecosystem.observability.events import emit_event


class LLMClient:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._sync_client = httpx.Client()
        self.last_model_used = ""

    def _ollama_options_for_model(self, model: str, temperature: float) -> dict[str, Any]:
        """Merge global defaults with config/runtime.json ollama_model_options for this model."""
        merged: dict[str, Any] = {
            "temperature": float(temperature),
            "num_ctx": int(self.settings.model_num_ctx),
        }
        extras = self.settings.ollama_model_options.get(model, {})
        if extras:
            merged.update(extras)
        merged["temperature"] = float(temperature)
        return merged

    def close(self) -> None:
        self._sync_client.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    @staticmethod
    def _gemma4_raw_user_prompt(*, model: str, json_format: bool) -> bool:
        """Gemma4 follows plain user text well; skip [SYSTEM] wrapper unless JSON schema is required."""
        if json_format:
            return False
        return str(model or "").strip().lower().startswith("gemma4")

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
        encoded_images = self._encode_images(images or [])
        active_model = model
        self.last_model_used = active_model
        payload = self._build_generate_payload(
            prompt=prompt,
            model=active_model,
            system_prompt=system_prompt,
            temperature=temperature,
            json_format=json_format,
            keep_alive=keep_alive,
            encoded_images=encoded_images,
        )

        last_exc: httpx.HTTPError | None = None
        request_url = self.settings.ollama_url
        fallback_used = False
        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in range(4):
                try:
                    response = await client.post(request_url, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    self.last_model_used = active_model
                    return data.get("response", "").strip()
                except httpx.HTTPError as exc:
                    if isinstance(exc, httpx.HTTPStatusError):
                        # localhost -> 127.0.0.1 fallback on 403
                        fallback_url = self._localhost_fallback_url(request_url)
                        if exc.response.status_code == 403 and fallback_url and fallback_url != request_url:
                            request_url = fallback_url
                            continue
                        fallback_model = self._fallback_model_for(active_model)
                        if exc.response.status_code == 403 and fallback_model and not fallback_used:
                            failed_model = active_model
                            active_model = fallback_model
                            self.last_model_used = active_model
                            fallback_used = True
                            request_url = self.settings.ollama_url
                            payload = self._build_generate_payload(
                                prompt=prompt,
                                model=active_model,
                                system_prompt=system_prompt,
                                temperature=temperature,
                                json_format=json_format,
                                keep_alive=keep_alive,
                                encoded_images=encoded_images,
                            )
                            emit_event(
                                "progress",
                                {
                                    "step": "MODEL_FALLBACK",
                                    "message": f"Model {failed_model} returned 403; falling back to {active_model}.",
                                    "from_model": failed_model,
                                    "to_model": active_model,
                                    "status_code": 403,
                                },
                            )
                            continue
                        # 403 = model not loaded or Ollama busy; warmup and wait before retry
                        if exc.response.status_code == 403 and attempt < 3:
                            await asyncio.to_thread(self.warmup_model, active_model)
                            await asyncio.sleep(5.0)
                            continue
                    last_exc = exc
                    if attempt == 0:
                        await asyncio.to_thread(self.warmup_model, active_model)
                        await asyncio.sleep(1.0)
                        continue
                    if attempt >= 3:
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

        warm_opts = self._ollama_options_for_model(model, 0.0)
        warm_opts["num_ctx"] = min(int(warm_opts.get("num_ctx", self.settings.model_num_ctx)), 2048)
        warm_opts["num_predict"] = 1
        payload: dict[str, Any] = {
            "model": model,
            "prompt": "ping",
            "stream": False,
            "keep_alive": self.settings.model_keep_alive,
            "options": warm_opts,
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

    def _build_generate_payload(
        self,
        *,
        prompt: str,
        model: str,
        system_prompt: str,
        temperature: float,
        json_format: bool,
        keep_alive: str | int | None,
        encoded_images: list[str],
    ) -> dict[str, Any]:
        effective_system = (
            ""
            if self._gemma4_raw_user_prompt(model=model, json_format=json_format)
            else (system_prompt or "")
        )
        payload: dict[str, Any] = {
            "model": model,
            "prompt": self._merge_prompt(effective_system, prompt),
            "stream": False,
            "keep_alive": keep_alive if keep_alive is not None else self.settings.model_keep_alive,
            "options": self._ollama_options_for_model(model, temperature),
        }
        if json_format:
            payload["format"] = "json"
        if encoded_images:
            payload["images"] = encoded_images
        return payload

    def _fallback_model_for(self, model: str) -> str:
        requested = str(model or "").strip()
        fallback = ""
        if requested == self.settings.coder_model:
            fallback = self.settings.coder_model_fallback
        elif requested == self.settings.reasoning_model or requested.endswith(":cloud"):
            fallback = self.settings.reasoning_model_fallback
        fallback = str(fallback or "").strip()
        if not fallback or fallback == requested:
            return ""
        return fallback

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
    def _localhost_fallback_url(url: str) -> str | None:
        parsed = urlsplit(url)
        if parsed.hostname != "localhost":
            return None
        netloc = parsed.netloc
        if "@" in netloc:
            auth, host_port = netloc.rsplit("@", 1)
            host_port = host_port.replace("localhost", "127.0.0.1", 1)
            new_netloc = f"{auth}@{host_port}"
        else:
            new_netloc = netloc.replace("localhost", "127.0.0.1", 1)
        return urlunsplit((parsed.scheme, new_netloc, parsed.path, parsed.query, parsed.fragment))

    @staticmethod
    def _encode_images(images: list[str | Path]) -> list[str]:
        encoded: list[str] = []
        for item in images:
            path = Path(item)
            encoded.append(base64.b64encode(path.read_bytes()).decode("ascii"))
        return encoded
