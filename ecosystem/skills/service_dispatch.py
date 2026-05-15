from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from .service_client import (
    ServiceSkillClient,
    load_service_skill_client,
)

if TYPE_CHECKING:
    from .registry import RegisteredSkill, SkillRepoRegistry


_dispatch_logger = logging.getLogger(__name__)


def service_health_is_ready(payload: dict[str, Any] | None) -> bool:
    if not isinstance(payload, dict):
        return False
    status = str(payload.get("status") or "").strip().lower()
    available = payload.get("available")
    if available is False:
        return False
    return status in {"available", "pass", "running", "degraded"}


def unwrap_service_result_payload(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    artifacts = payload.get("artifacts")
    if isinstance(artifacts, dict) and isinstance(artifacts.get("result"), dict):
        return dict(artifacts.get("result") or {})
    return dict(payload)


def unwrap_tool_response_output(payload: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    output = payload.get("output")
    if isinstance(output, dict):
        return dict(output)
    return None


def probe_registered_service_health(
    registered_skill: "RegisteredSkill",
    *,
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
    try:
        client = load_service_skill_client(registered_skill)
        payload = client.healthcheck_sync(timeout_seconds=timeout_seconds)
    except Exception as exc:
        return {
            "status": "blocked",
            "available": False,
            "detail": f"service_probe_failed:{exc}",
        }
    return dict(payload) if isinstance(payload, dict) else {"status": "unknown", "available": False}


def resolve_service_skill_client(
    capability: str,
    *,
    registry: "SkillRepoRegistry | None" = None,
) -> ServiceSkillClient | None:
    if registry is None:
        from .registry import SkillRepoRegistry

        registry = SkillRepoRegistry()
    registered = registry.resolve_capability(capability)
    if registered is None or registered.status != "enabled" or registered.mode != "service":
        return None
    return load_service_skill_client(registered)


async def execute_service_skill(
    *,
    capability: str,
    parameters: dict[str, Any],
    task_id: str,
    session_id: str | None = None,
    registry: "SkillRepoRegistry | None" = None,
    health_timeout_seconds: float | None = None,
    verify_health: bool = True,
) -> dict[str, Any] | None:
    tool_response = await execute_service_tool(
        tool=capability,
        input=parameters,
        context={
            "task_id": task_id,
            "session_id": session_id,
        },
        registry=registry,
        health_timeout_seconds=health_timeout_seconds,
        verify_health=verify_health,
    )
    return unwrap_tool_response_output(tool_response)


async def execute_service_tool(
    *,
    tool: str,
    input: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
    registry: "SkillRepoRegistry | None" = None,
    health_timeout_seconds: float | None = None,
    verify_health: bool = True,
) -> dict[str, Any] | None:
    client = resolve_service_skill_client(tool, registry=registry)
    if client is None:
        return None
    try:
        if verify_health and not service_health_is_ready(await client.healthcheck(timeout_seconds=health_timeout_seconds)):
            return None
        payload = await client.execute_tool(
            tool=tool,
            input=dict(input or {}),
            context=dict(context or {}),
        )
    except Exception as exc:
        _dispatch_logger.warning(
            "service_dispatch: execute_service_tool failed for capability=%r: %s",
            tool,
            exc,
            exc_info=True,
        )
        return None
    return dict(payload) if isinstance(payload, dict) else None


def execute_service_skill_sync(
    *,
    capability: str,
    parameters: dict[str, Any],
    task_id: str,
    session_id: str | None = None,
    registry: "SkillRepoRegistry | None" = None,
    health_timeout_seconds: float | None = None,
    verify_health: bool = True,
) -> dict[str, Any] | None:
    tool_response = execute_service_tool_sync(
        tool=capability,
        input=parameters,
        context={
            "task_id": task_id,
            "session_id": session_id,
        },
        registry=registry,
        health_timeout_seconds=health_timeout_seconds,
        verify_health=verify_health,
    )
    return unwrap_tool_response_output(tool_response)


def execute_service_tool_sync(
    *,
    tool: str,
    input: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
    registry: "SkillRepoRegistry | None" = None,
    health_timeout_seconds: float | None = None,
    verify_health: bool = True,
) -> dict[str, Any] | None:
    client = resolve_service_skill_client(tool, registry=registry)
    if client is None:
        return None
    try:
        if verify_health and not service_health_is_ready(client.healthcheck_sync(timeout_seconds=health_timeout_seconds)):
            return None
        payload = client.execute_tool_sync(
            tool=tool,
            input=dict(input or {}),
            context=dict(context or {}),
        )
    except Exception as exc:
        _dispatch_logger.warning(
            "service_dispatch: execute_service_tool_sync failed for capability=%r: %s",
            tool,
            exc,
            exc_info=True,
        )
        return None
    return dict(payload) if isinstance(payload, dict) else None


def healthcheck_service_skill_sync(
    capability: str,
    *,
    registry: "SkillRepoRegistry | None" = None,
    timeout_seconds: float | None = None,
) -> dict[str, Any] | None:
    client = resolve_service_skill_client(capability, registry=registry)
    if client is None:
        return None
    try:
        payload = client.healthcheck_sync(timeout_seconds=timeout_seconds)
    except Exception as exc:
        _dispatch_logger.warning(
            "service_dispatch: healthcheck failed for capability=%r: %s",
            capability,
            exc,
            exc_info=True,
        )
        return None
    return dict(payload) if isinstance(payload, dict) else None