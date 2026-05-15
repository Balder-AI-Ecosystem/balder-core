from __future__ import annotations

import asyncio
import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import LLMClient, get_model_roles

_VISION_OBSERVER_LOCK = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_local_model_name(model: str) -> bool:
    normalized = str(model or "").strip().lower()
    return bool(normalized) and "cloud" not in normalized


class ScreenshotVisionInspector:
    def __init__(
        self,
        *,
        client: LLMClient | None = None,
        model: str | None = None,
        release_model_after_call: bool = True,
    ) -> None:
        self.client = client or LLMClient()
        roles = get_model_roles()
        self.model = model or str(roles.get("vision_reasoner") or roles.get("vision_analyst") or roles.get("fast_responder") or "")
        self.release_model_after_call = release_model_after_call
        self.state_path = get_settings().state_dir / "vision_model_runtime.json"
        self._cache: dict[str, dict[str, Any]] = {}

    def inspect_text(self, *, image_path: Path, expected_text: str, context: str) -> dict[str, Any]:
        if not image_path.exists():
            return {
                "supported": False,
                "verified": False,
                "detail": f"Screenshot does not exist: {image_path}",
            }
        if not self.model:
            return {
                "supported": False,
                "verified": False,
                "detail": "No vision-capable model is configured.",
            }
        prompt = (
            "Inspect this screenshot and answer in JSON with keys "
            "`visible` (boolean), `confidence` (0..1), `evidence` (string), `summary` (string). "
            f"Expected text or cue: {expected_text}. "
            f"Context: {context}."
        )
        try:
            payload = self._invoke_vision_json(
                prompt=prompt,
                system_prompt="You are a strict screenshot verifier for GUI automation evidence.",
                image_path=image_path,
            )
            return {
                "supported": True,
                "verified": bool(payload.get("visible")),
                "confidence": float(payload.get("confidence") or 0.0),
                "evidence": str(payload.get("evidence") or ""),
                "summary": str(payload.get("summary") or ""),
                "model": self.model,
            }
        except Exception as exc:
            return {
                "supported": False,
                "verified": False,
                "detail": str(exc),
                "model": self.model,
            }

    def describe_screen(self, *, image_path: Path, goal: str, context: str) -> dict[str, Any]:
        if not image_path.exists():
            return {
                "supported": False,
                "detail": f"Screenshot does not exist: {image_path}",
            }
        if not self.model:
            return {
                "supported": False,
                "detail": "No vision-capable model is configured.",
            }
        prompt = (
            "Inspect this screenshot and answer in JSON with keys "
            "`visible` (boolean), `confidence` (0..1), `summary` (string), "
            "`visible_text` (string), `key_points` (array of strings), `page_hint` (string), "
            "`form_controls` (array of short strings), `modal_or_banner` (string), "
            "`safety_cues` (array of strings), `validation_errors` (array of strings). "
            f"Goal: {goal}. Context: {context}."
        )
        try:
            payload = self._invoke_vision_json(
                prompt=prompt,
                system_prompt=(
                    "You are a strict screenshot reader for browser automation. "
                    "Describe only what is visible in the screenshot."
                ),
                image_path=image_path,
            )
            return {
                "supported": True,
                "visible": bool(payload.get("visible")),
                "confidence": float(payload.get("confidence") or 0.0),
                "summary": str(payload.get("summary") or ""),
                "visible_text": str(payload.get("visible_text") or ""),
                "key_points": [str(item) for item in (payload.get("key_points") or []) if str(item).strip()],
                "page_hint": str(payload.get("page_hint") or ""),
                "form_controls": [str(item) for item in (payload.get("form_controls") or []) if str(item).strip()],
                "modal_or_banner": str(payload.get("modal_or_banner") or ""),
                "safety_cues": [str(item) for item in (payload.get("safety_cues") or []) if str(item).strip()],
                "validation_errors": [str(item) for item in (payload.get("validation_errors") or []) if str(item).strip()],
                "model": self.model,
            }
        except Exception as exc:
            return {
                "supported": False,
                "detail": str(exc),
                "model": self.model,
            }

    def locate_click_target(self, *, image_path: Path, target_label: str, context: str) -> dict[str, Any]:
        if not image_path.exists():
            return {
                "supported": False,
                "detail": f"Screenshot does not exist: {image_path}",
            }
        if not self.model:
            return {
                "supported": False,
                "detail": "No vision-capable model is configured.",
            }
        prompt = (
            "Inspect this screenshot and answer in JSON with keys "
            "`found` (boolean), `confidence` (0..1), `x` (integer), `y` (integer), `reason` (string), "
            "`matched_text` (string), `element_role` (string), `ambiguous` (boolean), `alternatives` (array of strings). "
            f"Target label or control to click: {target_label}. "
            f"Context: {context}. "
            "When multiple similar targets exist, use the context to disambiguate. "
            "Set `ambiguous=true` if more than one visible target could plausibly match. "
            "Return the approximate center point of the clickable target in screen coordinates."
        )
        try:
            payload = self._invoke_vision_json(
                prompt=prompt,
                system_prompt=(
                    "You are a strict GUI target locator. "
                    "Only return coordinates when the target is visibly present in the screenshot."
                ),
                image_path=image_path,
            )
            return {
                "supported": True,
                "found": bool(payload.get("found")),
                "confidence": float(payload.get("confidence") or 0.0),
                "x": int(payload.get("x") or 0),
                "y": int(payload.get("y") or 0),
                "reason": str(payload.get("reason") or ""),
                "matched_text": str(payload.get("matched_text") or ""),
                "element_role": str(payload.get("element_role") or ""),
                "ambiguous": bool(payload.get("ambiguous")),
                "alternatives": [str(item) for item in (payload.get("alternatives") or []) if str(item).strip()],
                "model": self.model,
            }
        except Exception as exc:
            return {
                "supported": False,
                "detail": str(exc),
                "model": self.model,
            }

    def _invoke_vision_json(self, *, prompt: str, system_prompt: str, image_path: Path) -> dict[str, Any]:
        cache_key = self._cache_key(prompt=prompt, system_prompt=system_prompt, image_path=image_path)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return dict(cached)
        with _VISION_OBSERVER_LOCK:
            cached = self._cache.get(cache_key)
            if cached is not None:
                return dict(cached)
            local_model = _is_local_model_name(self.model)
            running_before = sorted(self.client.list_running_models())
            unloaded_models: list[str] = []
            if local_model:
                for running_model in running_before:
                    if running_model != self.model and _is_local_model_name(running_model):
                        if self.client.unload_model(running_model):
                            unloaded_models.append(running_model)
            self._write_runtime_state(
                {
                    "updated_at": _utc_now(),
                    "status": "running",
                    "active_model": self.model,
                    "release_model_after_call": self.release_model_after_call,
                    "running_before": running_before,
                    "unloaded_models": unloaded_models,
                }
            )
            try:
                raw = asyncio.run(
                    self.client.generate(
                        prompt,
                        model=self.model,
                        system_prompt=system_prompt,
                        json_format=True,
                        timeout=60,
                        keep_alive=0 if local_model and self.release_model_after_call else None,
                        images=[image_path],
                    )
                )
                payload = self.client.parse_json(raw)
                self._cache[cache_key] = dict(payload)
                self._write_runtime_state(
                    {
                        "updated_at": _utc_now(),
                        "status": "completed",
                        "active_model": None if self.release_model_after_call else self.model,
                        "last_model": self.model,
                        "release_model_after_call": self.release_model_after_call,
                        "running_before": running_before,
                        "unloaded_models": unloaded_models,
                    }
                )
                return payload
            except Exception:
                self._write_runtime_state(
                    {
                        "updated_at": _utc_now(),
                        "status": "failed",
                        "active_model": self.model,
                        "last_model": self.model,
                        "release_model_after_call": self.release_model_after_call,
                        "running_before": running_before,
                        "unloaded_models": unloaded_models,
                    }
                )
                raise
            finally:
                if local_model and self.release_model_after_call:
                    self.client.unload_model(self.model)
                    self._write_runtime_state(
                        {
                            "updated_at": _utc_now(),
                            "status": "idle",
                            "active_model": None,
                            "last_model": self.model,
                            "released_after_call": True,
                            "release_model_after_call": self.release_model_after_call,
                            "running_before": running_before,
                            "unloaded_models": unloaded_models,
                        }
                    )

    def _write_runtime_state(self, payload: dict[str, Any]) -> None:
        try:
            self.state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _cache_key(self, *, prompt: str, system_prompt: str, image_path: Path) -> str:
        digest = hashlib.sha256()
        digest.update(str(self.model or "").encode("utf-8", errors="ignore"))
        digest.update(b"\0")
        digest.update(prompt.encode("utf-8", errors="ignore"))
        digest.update(b"\0")
        digest.update(system_prompt.encode("utf-8", errors="ignore"))
        digest.update(b"\0")
        try:
            digest.update(image_path.read_bytes())
        except OSError:
            digest.update(str(image_path).encode("utf-8", errors="ignore"))
        return digest.hexdigest()
