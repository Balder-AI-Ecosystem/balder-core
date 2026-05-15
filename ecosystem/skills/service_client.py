from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from .registry import RegisteredSkill


def _strip_slashes(value: str) -> str:
    return str(value or "").strip().strip("/")


def build_service_compatibility_execute_body(
    *,
    tool: str,
    input: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    context_payload = dict(context or {})
    return {
        "capability": str(tool or "").strip(),
        "parameters": dict(input or {}),
        "task_id": str(context_payload.get("task_id") or "").strip(),
        "session_id": context_payload.get("session_id"),
    }


def normalize_service_tool_response(
    payload: dict[str, Any] | None,
    *,
    tool: str | None = None,
) -> dict[str, Any]:
    raw_payload = dict(payload or {}) if isinstance(payload, dict) else {}
    status = str(raw_payload.get("status") or "failed").strip().lower()
    failure_category = str(raw_payload.get("failure_category") or "").strip() or None
    detail = str(raw_payload.get("detail") or "").strip()
    artifacts = raw_payload.get("artifacts") if isinstance(raw_payload.get("artifacts"), dict) else {}
    result_payload = artifacts.get("result") if isinstance(artifacts, dict) else None
    if isinstance(result_payload, dict):
        output = dict(result_payload)
    else:
        output = dict(raw_payload)

    ok = status in {"completed", "preview", "awaiting_confirmation"} and not failure_category
    error = None
    if not ok:
        error = {
            "code": failure_category or status or "service_error",
            "message": detail or "Service skill execution failed.",
            "retryable": (failure_category or "") in {"timeout", "external_service", "tool_unavailable", "sandbox_unavailable"},
            "category": failure_category or "service",
        }

    meta: dict[str, Any] = {
        "task_id": str(raw_payload.get("task_id") or "").strip() or None,
        "status": status or None,
        "module_name": str(raw_payload.get("module_name") or "").strip() or None,
        "next_actions": list(raw_payload.get("next_actions") or []),
    }
    if detail:
        meta["detail"] = detail

    return {
        "ok": ok,
        "tool": str(tool or raw_payload.get("capability") or "").strip(),
        "output": output,
        "error": error,
        "meta": {key: value for key, value in meta.items() if value not in (None, [], "")},
    }


@dataclass
class ServiceSkillClient:
    registered_skill: "RegisteredSkill"

    @property
    def manifest(self):
        return self.registered_skill.manifest

    @property
    def base_url(self) -> str:
        manifest = self.manifest
        if manifest is None:
            return ""
        return str(manifest.service.get("base_url") or "").strip().rstrip("/")

    @property
    def execute_url(self) -> str:
        manifest = self.manifest
        if manifest is None:
            return ""
        base_url = self.base_url
        execute_path = _strip_slashes(str(manifest.service.get("execute_path") or "execute"))
        return f"{base_url}/{execute_path}" if base_url else ""

    @property
    def health_url(self) -> str:
        manifest = self.manifest
        if manifest is None:
            return ""
        health_url = str(manifest.healthcheck.get("url") or "").strip()
        if health_url:
            return health_url
        base_url = self.base_url
        health_path = _strip_slashes(str(manifest.service.get("health_path") or "health"))
        return f"{base_url}/{health_path}" if base_url else ""

    @property
    def timeout_seconds(self) -> float:
        manifest = self.manifest
        timeout_ms = int(manifest.timeout_ms if manifest is not None else 30000)
        return max(1.0, timeout_ms / 1000.0)

    async def healthcheck(self, *, timeout_seconds: float | None = None) -> dict[str, Any]:
        timeout = timeout_seconds if timeout_seconds is not None else self.timeout_seconds
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(self.health_url)
            response.raise_for_status()
            payload = response.json()
        return dict(payload) if isinstance(payload, dict) else {"status": "unknown"}

    def healthcheck_sync(self, *, timeout_seconds: float | None = None) -> dict[str, Any]:
        timeout = timeout_seconds if timeout_seconds is not None else self.timeout_seconds
        with httpx.Client(timeout=timeout) as client:
            response = client.get(self.health_url)
            response.raise_for_status()
            payload = response.json()
        return dict(payload) if isinstance(payload, dict) else {"status": "unknown"}

    async def execute(
        self,
        *,
        capability: str,
        parameters: dict[str, Any],
        task_id: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        body = build_service_compatibility_execute_body(
            tool=capability,
            input=parameters,
            context={
                "task_id": task_id,
                "session_id": session_id,
            },
        )
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(self.execute_url, json=body)
            response.raise_for_status()
            payload = response.json()
        return dict(payload) if isinstance(payload, dict) else {"status": "failed", "detail": "invalid_service_response"}

    def execute_sync(
        self,
        *,
        capability: str,
        parameters: dict[str, Any],
        task_id: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        body = build_service_compatibility_execute_body(
            tool=capability,
            input=parameters,
            context={
                "task_id": task_id,
                "session_id": session_id,
            },
        )
        with httpx.Client(timeout=self.timeout_seconds) as client:
            response = client.post(self.execute_url, json=body)
            response.raise_for_status()
            payload = response.json()
        return dict(payload) if isinstance(payload, dict) else {"status": "failed", "detail": "invalid_service_response"}

    async def execute_tool(
        self,
        *,
        tool: str,
        input: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = await self.execute(
            capability=tool,
            parameters=dict(input or {}),
            task_id=str((context or {}).get("task_id") or "").strip(),
            session_id=(context or {}).get("session_id"),
        )
        return normalize_service_tool_response(payload, tool=tool)

    def execute_tool_sync(
        self,
        *,
        tool: str,
        input: dict[str, Any] | None = None,
        context: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = self.execute_sync(
            capability=tool,
            parameters=dict(input or {}),
            task_id=str((context or {}).get("task_id") or "").strip(),
            session_id=(context or {}).get("session_id"),
        )
        return normalize_service_tool_response(payload, tool=tool)


def load_service_skill_client(registered_skill: RegisteredSkill) -> ServiceSkillClient:
    return ServiceSkillClient(registered_skill=registered_skill)