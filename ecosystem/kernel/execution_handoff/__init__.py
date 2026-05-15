"""Execution handoff facade from kernel plans to tool actions."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from ecosystem.contracts import TaskRequest
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.domains.desktop_control.tool_action_manager import ToolActionManager
from ecosystem.domains.memory.library import LibraryDocument
from ecosystem.skills import SkillRepoRegistry, build_execution_lab_module as build_execution_lab_module_compat, load_local_plugin_skill


_EXTERNAL_WEB_BROWSER_CAPABILITY = {
	("web_browser", "fetch"): "web_browser.fetch",
	("web_browser", "open_url"): "web_browser.open_url",
}

_EXTERNAL_BROWSER_SESSION_CAPABILITY = {
	("browser_session", "observe_page"): "browser_session.observe_page",
	("browser_session", "type_text"): "browser_session.type_text",
	("browser_session", "click_text"): "browser_session.click_text",
	("browser_session", "fill_field"): "browser_session.fill_field",
	("browser_session", "fill_form"): "browser_session.fill_form",
	("browser_session", "follow_link"): "browser_session.follow_link",
}

_EXTERNAL_MEMORY_RECALL_CAPABILITY = "memory_knowledge.retrieve_context"

_EXTERNAL_NAVIGATION_MEMORY_CAPABILITY = {
	"save_navigation_destination": "memory_knowledge.save_navigation_destination",
	"save_preferred_site": "memory_knowledge.save_preferred_site",
}


def payload_from_task_result(result) -> dict[str, Any]:
	payload = dict((result.artifacts or {}).get("result") or {})
	if "status" not in payload:
		payload["status"] = result.status
	if "detail" not in payload and result.detail:
		payload["detail"] = result.detail
	return payload


_payload_from_task_result = payload_from_task_result


def _hydrate_library_document(payload: dict[str, Any]) -> LibraryDocument | None:
	if not isinstance(payload, dict):
		return None
	path = str(payload.get("path") or "").strip()
	if not path:
		return None
	return LibraryDocument(
		path=path,
		zone=str(payload.get("zone") or "").strip(),
		source=str(payload.get("source") or "").strip(),
		score=float(payload.get("score") or 0.0),
		text=str(payload.get("text") or ""),
		metadata=dict(payload.get("metadata") or {}),
		lane=str(payload.get("lane") or "").strip(),
		canonical_zone=str(payload.get("canonical_zone") or "").strip(),
	)


def _external_web_browser_capability(request: ToolActionRequest) -> str | None:
	adapter_name = str(request.adapter_name or "").strip()
	action = str(request.action or "").strip()
	return _EXTERNAL_WEB_BROWSER_CAPABILITY.get((adapter_name, action))


def _execute_external_web_browser_skill(
	request: ToolActionRequest,
	*,
	session_id: str | None = None,
) -> dict[str, Any] | None:
	capability = _external_web_browser_capability(request)
	if not capability:
		return None
	registry = SkillRepoRegistry()
	registered = registry.resolve_capability(capability)
	if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
		return None
	skill = load_local_plugin_skill(registered)
	task_request = TaskRequest(
		task_id=f"web-browser-skill-{uuid4().hex}",
		task_type=capability,
		capability=capability,
		parameters={
			"target": str(request.target or "").strip(),
			"policy_approved": bool(request.policy_approved),
			"timeout_seconds": int(request.timeout_seconds or 30),
			**dict(request.parameters or {}),
		},
		risk_class="read_only",
		session_id=session_id,
	)
	result = skill.execute(task_request)
	return _payload_from_task_result(result)


def _external_browser_session_capability(request: ToolActionRequest) -> str | None:
	adapter_name = str(request.adapter_name or "").strip()
	action = str(request.action or "").strip()
	return _EXTERNAL_BROWSER_SESSION_CAPABILITY.get((adapter_name, action))


def _execute_external_browser_session_skill(
	request: ToolActionRequest,
	*,
	session_id: str | None = None,
) -> dict[str, Any] | None:
	capability = _external_browser_session_capability(request)
	if not capability:
		return None
	registry = SkillRepoRegistry()
	registered = registry.resolve_capability(capability)
	if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
		return None
	skill = load_local_plugin_skill(registered)
	task_request = TaskRequest(
		task_id=f"browser-session-skill-{uuid4().hex}",
		task_type=capability,
		capability=capability,
		parameters={
			"target": request.target,
			"dry_run": bool(request.dry_run),
			"confirmed": bool(request.confirmed),
			"confirmation_token": request.confirmation_token,
			"policy_approved": bool(request.policy_approved),
			"timeout_seconds": int(request.timeout_seconds or 45),
			**dict(request.parameters or {}),
		},
		risk_class="external_side_effect",
		session_id=session_id,
	)
	result = skill.execute(task_request)
	return _payload_from_task_result(result)


def _execute_external_memory_recall_skill(
	*,
	query: str,
	top_k: int | None = None,
	profile_id: str | None = None,
	session_id: str | None = None,
) -> dict[str, Any] | None:
	registry = SkillRepoRegistry()
	registered = registry.resolve_capability(_EXTERNAL_MEMORY_RECALL_CAPABILITY)
	if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
		return None
	skill = load_local_plugin_skill(registered)
	task_request = TaskRequest(
		task_id=f"memory-recall-skill-{uuid4().hex}",
		task_type=_EXTERNAL_MEMORY_RECALL_CAPABILITY,
		capability=_EXTERNAL_MEMORY_RECALL_CAPABILITY,
		parameters={
			"query": str(query or "").strip(),
			"top_k": top_k,
			"profile_id": profile_id,
		},
		risk_class="read_only",
		session_id=session_id,
	)
	result = skill.execute(task_request)
	return _payload_from_task_result(result)


def _execute_external_navigation_memory_skill(
	*,
	operation: str,
	parameters: dict[str, Any],
	session_id: str | None = None,
) -> dict[str, Any] | None:
	capability = _EXTERNAL_NAVIGATION_MEMORY_CAPABILITY.get(str(operation or "").strip())
	if not capability:
		return None
	registry = SkillRepoRegistry()
	registered = registry.resolve_capability(capability)
	if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
		return None
	skill = load_local_plugin_skill(registered)
	task_request = TaskRequest(
		task_id=f"navigation-memory-skill-{uuid4().hex}",
		task_type=capability,
		capability=capability,
		parameters=dict(parameters or {}),
		risk_class="local_write",
		session_id=session_id,
	)
	result = skill.execute(task_request)
	return _payload_from_task_result(result)


def build_execution_lab_module(
	*,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	tool_manager: ToolActionManager | None = None,
	lab_runtime_inspector: Any | None = None,
) -> Any:
	return build_execution_lab_module_compat(
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		tool_manager=tool_manager,
		lab_runtime_inspector=lab_runtime_inspector,
	)


async def execute_lab_tool_action_async(
	request: ToolActionRequest,
	*,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	execution_module: Any | None = None,
) -> dict[str, Any]:
	module = execution_module or build_execution_lab_module(
		state_dir=state_dir,
		outputs_dir=outputs_dir,
	)
	return await module.execute_tool_action_async(request)


async def execute_browser_tool_action_async(
	request: ToolActionRequest,
	*,
	session_id: str | None = None,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	execution_module: Any | None = None,
) -> dict[str, Any]:
	if str(request.adapter_name or "").strip() == "web_browser" and str(request.action or "").strip() == "fetch":
		return await execute_lab_tool_action_async(
			request,
			state_dir=state_dir,
			outputs_dir=outputs_dir,
			execution_module=execution_module,
		)
	try:
		payload = _execute_external_web_browser_skill(request, session_id=session_id)
	except Exception:
		payload = None
	if payload is not None:
		return {
			"status": str(payload.get("status") or "failed"),
			"detail": str(payload.get("detail") or ""),
			"output": {"evidence": dict(payload.get("evidence") or {})},
			"artifacts": {"result": payload},
		}
	return await execute_lab_tool_action_async(
		request,
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		execution_module=execution_module,
	)


async def execute_browser_session_tool_action_async(
	request: ToolActionRequest,
	*,
	session_id: str | None = None,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	execution_module: Any | None = None,
) -> dict[str, Any]:
	try:
		payload = _execute_external_browser_session_skill(request, session_id=session_id)
	except Exception:
		payload = None
	if payload is not None:
		return {
			"status": str(payload.get("status") or "failed"),
			"detail": str(payload.get("detail") or ""),
			"output": {"evidence": dict(payload.get("evidence") or {})},
			"artifacts": {"result": payload},
		}
	return await execute_lab_tool_action_async(
		request,
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		execution_module=execution_module,
	)


def execute_browser_session_tool_action_sync(
	request: ToolActionRequest,
	*,
	tool_manager,
	session_id: str | None = None,
) -> dict[str, Any]:
	try:
		payload = _execute_external_browser_session_skill(request, session_id=session_id)
	except Exception:
		payload = None
	if payload is not None:
		return {
			"status": str(payload.get("status") or "failed"),
			"detail": str(payload.get("detail") or ""),
			"output": {"evidence": dict(payload.get("evidence") or {})},
			"artifacts": {"result": payload},
		}
	return tool_manager.execute(request)


async def execute_memory_recall_async(
	query: str,
	*,
	kb=None,
	top_k: int | None = None,
	profile_id: str | None = None,
	session_id: str | None = None,
) -> dict[str, Any] | None:
	payload = await asyncio.to_thread(
		_execute_external_memory_recall_skill,
		query=str(query or "").strip(),
		top_k=top_k,
		profile_id=profile_id,
		session_id=session_id,
	)
	if payload is None:
		return None
	hits: list[LibraryDocument] = []
	for item in list(payload.get("hits") or []):
		hit = _hydrate_library_document(item)
		if hit is not None:
			hits.append(hit)
	if kb is not None:
		setattr(kb, "last_query_plan", {"primary_lane": str(payload.get("primary_lane") or "").strip()})
		setattr(kb, "knowledge_conflict_score", float(payload.get("knowledge_conflict_score") or 0.0))
		setattr(kb, "last_grounding_contract", dict(payload.get("grounding_contract") or {}))
	return {
		"context": str(payload.get("context") or ""),
		"hits": hits,
		"external_skill_used": True,
	}


async def execute_navigation_memory_skill_async(
	*,
	operation: str,
	parameters: dict[str, Any],
	session_id: str | None = None,
) -> dict[str, Any] | None:
	return await asyncio.to_thread(
		_execute_external_navigation_memory_skill,
		operation=str(operation or "").strip(),
		parameters=dict(parameters or {}),
		session_id=session_id,
	)


def build_browser_open_url_request(url: str, *, timeout_seconds: int = 20) -> ToolActionRequest:
	return ToolActionRequest(
		adapter_name="web_browser",
		action="open_url",
		target=str(url or "").strip(),
		policy_approved=True,
		timeout_seconds=max(1, int(timeout_seconds or 20)),
	)


def build_browser_fetch_request(target: str, *, timeout_seconds: int = 30) -> ToolActionRequest:
	return ToolActionRequest(
		adapter_name="web_browser",
		action="fetch",
		target=str(target or "").strip(),
		policy_approved=True,
		timeout_seconds=max(1, int(timeout_seconds or 30)),
	)


async def execute_browser_open_url_async(
	url: str,
	*,
	session_id: str | None = None,
	timeout_seconds: int = 20,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	execution_module: ExecutionLabModule | None = None,
) -> dict[str, Any]:
	return await execute_browser_tool_action_async(
		build_browser_open_url_request(url, timeout_seconds=timeout_seconds),
		session_id=session_id,
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		execution_module=execution_module,
	)


async def execute_browser_fetch_async(
	target: str,
	*,
	session_id: str | None = None,
	timeout_seconds: int = 30,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	execution_module: ExecutionLabModule | None = None,
) -> dict[str, Any]:
	return await execute_browser_tool_action_async(
		build_browser_fetch_request(target, timeout_seconds=timeout_seconds),
		session_id=session_id,
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		execution_module=execution_module,
	)


def execution_lab_runtime_snapshot(
	*,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	tool_manager: ToolActionManager | None = None,
	execution_module: ExecutionLabModule | None = None,
) -> dict[str, Any]:
	module = execution_module or build_execution_lab_module(
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		tool_manager=tool_manager,
	)
	return module.runtime_snapshot()


def execution_lab_module_manifest(
	*,
	state_dir: Path | None = None,
	outputs_dir: Path | None = None,
	tool_manager: ToolActionManager | None = None,
	execution_module: ExecutionLabModule | None = None,
):
	module = execution_module or build_execution_lab_module(
		state_dir=state_dir,
		outputs_dir=outputs_dir,
		tool_manager=tool_manager,
	)
	return module.module_manifest()


__all__ = [
	"ExecutionLabModule",
	"ToolActionManager",
	"ToolActionRequest",
	"build_browser_fetch_request",
	"build_browser_open_url_request",
	"build_execution_lab_module",
	"execute_browser_fetch_async",
	"execute_browser_open_url_async",
	"execute_browser_tool_action_async",
	"execute_memory_recall_async",
	"execute_navigation_memory_skill_async",
	"execute_lab_tool_action_async",
	"execution_lab_module_manifest",
	"execution_lab_runtime_snapshot",
	"payload_from_task_result",
]
