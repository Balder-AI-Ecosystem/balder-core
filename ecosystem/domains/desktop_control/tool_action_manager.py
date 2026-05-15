"""Registry and execution for desktop tool adapters (`ToolActionManager`)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ecosystem.config import get_settings
from ecosystem.domains.connectors import ConnectorsModule
from ecosystem.governance_layer.tool_registry import ModuleManifestRegistry, ToolAdapterContract, ToolAdapterRegistry
from ecosystem.observability.audit import write_action_audit_record
from ecosystem.skills import SkillRepoRegistry, load_local_plugin_skill
from ecosystem.contracts import TaskRequest

from .browser_module import BrowserAutomationModule
from .browser_session_tool_adapter import BrowserSessionToolAdapter
from .browser_tool_adapter import BrowserToolAdapter
from .google_workspace_tool_adapters import GmailToolAdapter, GoogleDriveToolAdapter
from .gui_tool_adapter import GuiToolAdapter
from ecosystem.domains.web.search_adapter import WebSearchAdapter
from ecosystem.domains.web.web_crawler_adapter import WebCrawlerAdapter
from .software_tool_constants import DESKTOP_SAFETY_EVENTS
from .software_tool_helpers import _with_desktop_safety_event
from .software_tool_models import PendingToolConfirmation, ToolActionRequest, ToolActionResult, ToolAdapterRuntime


_EXTERNAL_CONNECTOR_CAPABILITIES = {
    ("google_drive", "list_files"): "google_drive.list_files",
    ("google_drive", "get_file"): "google_drive.get_file",
    ("gmail", "list_labels"): "gmail.list_labels",
    ("gmail", "list_messages"): "gmail.list_messages",
    ("gmail", "get_message"): "gmail.get_message",
}


class ToolActionManager:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        browser_automation_module: BrowserAutomationModule | None = None,
        connectors_module: ConnectorsModule | None = None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.latest_path = self.state_dir / "latest_tool_execution.json"
        self.history_path = self.state_dir / "tool_execution_history.jsonl"
        self.pending_path = self.state_dir / "pending_tool_confirmations.json"
        self.desktop_audit_dir = self.state_dir / "action_audit" / "desktop"
        self.connectors_module = connectors_module or ConnectorsModule(state_dir=self.state_dir)
        self.registry = ToolAdapterRegistry(
            state_dir=self.state_dir,
            connectors_module=self.connectors_module,
        )
        self.module_registry = ModuleManifestRegistry(state_dir=self.state_dir, tool_registry=self.registry)
        self.contracts = self.registry.default_contract_map()
        connector_manager = self.connectors_module.google_workspace
        self.browser_automation_module = browser_automation_module or BrowserAutomationModule(
            state_dir=self.state_dir,
            root_dir=self.settings.root_dir,
        )
        extension_bridge = self.browser_automation_module.extension_bridge
        debug_bridge = self.browser_automation_module.debug_bridge
        gui_adapter = GuiToolAdapter(
            outputs_dir=self.outputs_dir,
            state_dir=self.state_dir,
            broker_client=self.browser_automation_module.gui_broker_client,
        )
        browser_adapter = BrowserToolAdapter(extension_bridge=extension_bridge, debug_bridge=debug_bridge)
        self.browser_extension_bridge = extension_bridge
        self.browser_debug_bridge = debug_bridge
        self.adapters: dict[str, ToolAdapterRuntime] = {
            "web_browser": browser_adapter,
            "gui": gui_adapter,
            "google_drive": GoogleDriveToolAdapter(connector_manager=connector_manager),
            "gmail": GmailToolAdapter(connector_manager=connector_manager),
            "web_search": WebSearchAdapter(),
            "web_crawler": WebCrawlerAdapter(),
            "browser_session": BrowserSessionToolAdapter(
                outputs_dir=self.outputs_dir,
                state_dir=self.state_dir,
                browser_adapter=browser_adapter,
                extension_bridge=extension_bridge,
                debug_bridge=debug_bridge,
                gui_adapter=gui_adapter,
            ),
        }

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        request_id = self._request_id()
        updated_at = self._now()
        normalized_request = self._normalize_request(request)
        self.contracts = self.registry.default_contract_map()
        active_contracts = list(self.contracts.values())
        try:
            active_request = self._hydrate_confirmation_request(normalized_request)
        except KeyError as exc:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=normalized_request.adapter_name,
                    action=normalized_request.action,
                    target=normalized_request.target,
                    status="failed",
                    detail=str(exc),
                    dry_run=normalized_request.dry_run,
                    confirmed=normalized_request.confirmed,
                    policy_approved=normalized_request.policy_approved,
                    requires_confirmation=True,
                    failure_category="verification_failed",
                ),
                request=normalized_request,
            )

        contract = self.contracts.get(active_request.adapter_name)
        if contract is None:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="blocked",
                    detail=f"Unknown adapter: {active_request.adapter_name}",
                    dry_run=active_request.dry_run,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=False,
                    failure_category="tool_unavailable",
                ),
                request=active_request,
            )
        if not contract.enabled or contract.status != "available":
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="blocked",
                    detail=f"Adapter {active_request.adapter_name} is not available.",
                    dry_run=active_request.dry_run,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    failure_category="tool_unavailable",
                ),
                request=active_request,
                contract=contract,
            )
        task_request = active_request.to_task_request(task_id=request_id, contract=contract)
        resolution = self.module_registry.resolve_task_request(task_request, contracts=active_contracts)
        if resolution is None:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="blocked",
                    detail=f"Capability is not registered: {task_request.capability}",
                    dry_run=active_request.dry_run,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    failure_category="tool_unavailable",
                ),
                request=active_request,
                contract=contract,
            )
        adapter = self.adapters.get(active_request.adapter_name)
        if adapter is None:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="blocked",
                    detail=f"Adapter runtime for {active_request.adapter_name} is not configured.",
                    dry_run=active_request.dry_run,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    failure_category="tool_unavailable",
                ),
                request=active_request,
                contract=contract,
            )

        try:
            preview = adapter.preview(active_request)
        except ValueError as exc:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="blocked",
                    detail=str(exc),
                    dry_run=active_request.dry_run,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    failure_category="verification_failed",
                ),
                request=active_request,
                contract=contract,
            )
        confirmation_revalidation = self._revalidate_confirmation_identity(active_request, preview)
        if confirmation_revalidation is not None:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="blocked",
                    detail=str(confirmation_revalidation.get("detail") or "Confirmation preview is no longer valid."),
                    dry_run=False,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    preview=preview,
                    output={"evidence": dict(confirmation_revalidation.get("evidence") or {})},
                    failure_category="verification_failed",
                ),
                request=active_request,
                contract=contract,
            )
        active_request = self._enrich_request_from_preview(active_request, preview)
        setattr(active_request, "_preview", preview)

        if active_request.dry_run:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="preview",
                    detail="Dry run preview only.",
                    dry_run=True,
                    confirmed=False,
                    policy_approved=False,
                    requires_confirmation=contract.confirmation_required,
                    preview=preview,
                ),
                request=active_request,
                contract=contract,
            )

        if contract.confirmation_required and not active_request.confirmed and not active_request.policy_approved:
            pending = self._store_pending(active_request, preview)
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="awaiting_confirmation",
                    detail="Explicit confirmation token is required before executing this adapter action.",
                    dry_run=False,
                    confirmed=False,
                    policy_approved=False,
                    requires_confirmation=True,
                    confirmation_token=pending.confirmation_token,
                    preview=preview,
                ),
                request=active_request,
                contract=contract,
            )

        external_result = self._execute_external_skill_if_available(active_request)
        if external_result is not None:
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status=str(external_result.get("status") or "failed"),
                    detail=str(external_result.get("detail") or "Skill execution finished."),
                    dry_run=active_request.dry_run,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    preview=preview,
                    output={"evidence": dict(external_result.get("evidence") or {})},
                    failure_category=external_result.get("failure_category"),
                ),
                request=active_request,
                contract=contract,
            )

        try:
            output = adapter.execute(active_request)
            output = self._attach_registration_submit_confirmation(
                active_request,
                output,
                timeout_seconds=int(active_request.timeout_seconds or contract.timeout_seconds or 45),
            )
            output_status = str(output.get("status") or "completed")
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status=output_status,
                    detail=str(output.get("detail") or "Tool action completed."),
                    dry_run=False,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    preview=preview,
                    output={"evidence": output.get("evidence") or {}},
                    failure_category=output.get("failure_category"),
                ),
                request=active_request,
                contract=contract,
            )
        except Exception as exc:  # pragma: no cover - exercised by unit tests with mocks
            return self._write_result(
                ToolActionResult(
                    request_id=request_id,
                    updated_at=updated_at,
                    adapter_name=active_request.adapter_name,
                    action=active_request.action,
                    target=active_request.target,
                    status="failed",
                    detail=str(exc),
                    dry_run=False,
                    confirmed=active_request.confirmed,
                    policy_approved=active_request.policy_approved,
                    requires_confirmation=contract.confirmation_required,
                    preview=preview,
                    failure_category=self._classify_adapter_failure(active_request.adapter_name, exc),
                ),
                request=active_request,
                contract=contract,
            )

    def snapshot(self) -> dict[str, Any]:
        if not self.latest_path.exists():
            return {
                "updated_at": None,
                "status": "missing",
                "detail": "No tool execution has been recorded yet.",
                "path": str(self.latest_path),
            }
        payload = json.loads(self.latest_path.read_text(encoding="utf-8-sig"))
        payload["path"] = str(self.latest_path)
        return payload

    def pending_confirmations(self) -> dict[str, Any]:
        items = [asdict(item) for item in self._read_pending()]
        return {
            "updated_at": self._now(),
            "items": items,
            "count": len(items),
            "path": str(self.pending_path),
        }

    def gui_broker_snapshot(self) -> dict[str, Any]:
        return self.browser_automation_module.gui_broker_snapshot()

    def browser_extension_snapshot(self) -> dict[str, Any]:
        return self.browser_automation_module.extension_snapshot()

    def browser_debug_snapshot(self) -> dict[str, Any]:
        return self.browser_automation_module.debug_snapshot()

    def connectors_snapshot(self) -> dict[str, Any]:
        return self.connectors_module.runtime_snapshot()

    def _normalize_request(self, request: ToolActionRequest) -> ToolActionRequest:
        return ToolActionRequest(
            adapter_name=str(request.adapter_name or "").strip().lower(),
            action=str(request.action or "").strip().lower(),
            target=str(request.target).strip() if request.target is not None else None,
            parameters=dict(request.parameters or {}),
            dry_run=bool(request.dry_run),
            confirmed=bool(request.confirmed),
            policy_approved=bool(request.policy_approved),
            confirmation_token=str(request.confirmation_token or "").strip() or None,
            timeout_seconds=int(request.timeout_seconds) if request.timeout_seconds else None,
        )

    def _enrich_request_from_preview(self, request: ToolActionRequest, preview: dict[str, Any]) -> ToolActionRequest:
        parameters = dict(request.parameters or {})
        changed = False
        expected_process_id = int(preview.get("expected_process_id") or 0)
        expected_window_handle = str(preview.get("expected_window_handle") or "").strip()
        window_title = str(preview.get("window_title") or "").strip()
        if expected_process_id and not int(parameters.get("expected_process_id") or 0):
            parameters["expected_process_id"] = expected_process_id
            changed = True
        if expected_window_handle and not str(parameters.get("expected_window_handle") or "").strip():
            parameters["expected_window_handle"] = expected_window_handle
            changed = True
        if window_title and not str(parameters.get("window_title") or "").strip():
            parameters["window_title"] = window_title
            changed = True
        if not changed:
            return request
        request.parameters = parameters
        return request

    def _revalidate_confirmation_identity(
        self,
        request: ToolActionRequest,
        preview: dict[str, Any],
    ) -> dict[str, Any] | None:
        if not request.confirmed or not request.confirmation_token:
            return None
        parameters = dict(request.parameters or {})
        preview_process_id = int(preview.get("expected_process_id") or 0)
        preview_window_handle = str(preview.get("expected_window_handle") or "").strip()
        stored_process_id = int(parameters.get("expected_process_id") or 0)
        stored_window_handle = str(parameters.get("expected_window_handle") or "").strip()
        if stored_process_id and preview_process_id and stored_process_id != preview_process_id:
            return {
                "detail": "Desktop confirmation expired because the target window identity changed before execution.",
                "evidence": _with_desktop_safety_event(
                    {
                        "identity_mismatch": True,
                        "mismatch_field": "process_id",
                        "preview_process_id": stored_process_id,
                        "execution_process_id": preview_process_id,
                        "preview_window_handle": stored_window_handle,
                        "execution_window_handle": preview_window_handle,
                        "window_title": str(
                            preview.get("window_title") or parameters.get("window_title") or request.target or ""
                        ),
                    },
                    safety_event="desktop_confirmation_expired",
                ),
            }
        if stored_window_handle and preview_window_handle and stored_window_handle != preview_window_handle:
            return {
                "detail": "Desktop confirmation expired because the target window identity changed before execution.",
                "evidence": _with_desktop_safety_event(
                    {
                        "identity_mismatch": True,
                        "mismatch_field": "window_handle",
                        "preview_process_id": stored_process_id,
                        "execution_process_id": preview_process_id,
                        "preview_window_handle": stored_window_handle,
                        "execution_window_handle": preview_window_handle,
                        "window_title": str(
                            preview.get("window_title") or parameters.get("window_title") or request.target or ""
                        ),
                    },
                    safety_event="desktop_confirmation_expired",
                ),
            }
        return None

    def _hydrate_confirmation_request(self, request: ToolActionRequest) -> ToolActionRequest:
        if not request.confirmation_token:
            return request
        if not request.confirmed:
            raise KeyError("Confirmation token provided without confirmed=true.")
        pending_items = self._read_pending()
        pending = next((item for item in pending_items if item.confirmation_token == request.confirmation_token), None)
        if pending is None:
            raise KeyError(f"Confirmation token not found: {request.confirmation_token}")
        self._write_pending([item for item in pending_items if item.confirmation_token != request.confirmation_token])
        confirmed_request = pending.request
        confirmed_request.confirmed = True
        confirmed_request.policy_approved = False
        confirmed_request.confirmation_token = request.confirmation_token
        return confirmed_request

    def _store_pending(self, request: ToolActionRequest, preview: dict[str, Any]) -> PendingToolConfirmation:
        pending = PendingToolConfirmation(
            confirmation_token=f"confirm-{uuid4().hex[:16]}",
            created_at=self._now(),
            adapter_name=request.adapter_name,
            action=request.action,
            target=request.target,
            request=request,
            preview=preview,
        )
        items = self._read_pending()
        items.append(pending)
        self._write_pending(items)
        return pending

    def _attach_registration_submit_confirmation(
        self,
        request: ToolActionRequest,
        output: dict[str, Any],
        *,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        if request.adapter_name != "browser_session" or request.action != "fill_form":
            return output
        evidence = dict(output.get("evidence") or {})
        if not bool(evidence.get("submission_pending")):
            return output
        submit_label = str(evidence.get("submit_label") or "").strip()
        if not submit_label:
            return output
        parameters = dict(request.parameters or {})
        submit_parameters: dict[str, Any] = {
            "window_title_hint": str(evidence.get("window_title_hint") or parameters.get("window_title_hint") or parameters.get("window_title") or "").strip(),
            "navigation_target": str((evidence.get("navigation") or {}).get("url") or parameters.get("navigation_target") or "").strip(),
            "target_role": "button",
            "goal": f"Submit the registration form by clicking `{submit_label}` after explicit user confirmation.",
        }
        for key in ("expected_process_id", "expected_window_handle", "window_title"):
            value = parameters.get(key)
            if value is not None and str(value).strip():
                submit_parameters[key] = value
        last_field_evidence = self._last_completed_registration_field_evidence(evidence)
        if "expected_process_id" not in submit_parameters and int(last_field_evidence.get("process_id") or 0):
            submit_parameters["expected_process_id"] = int(last_field_evidence.get("process_id") or 0)
        if "expected_window_handle" not in submit_parameters and str(last_field_evidence.get("window_handle") or "").strip():
            submit_parameters["expected_window_handle"] = str(last_field_evidence.get("window_handle") or "").strip()
        if "window_title" not in submit_parameters and str(last_field_evidence.get("window_title") or "").strip():
            submit_parameters["window_title"] = str(last_field_evidence.get("window_title") or "").strip()
        submit_request = ToolActionRequest(
            adapter_name="browser_session",
            action="click_text",
            target=submit_label,
            parameters=submit_parameters,
            timeout_seconds=timeout_seconds,
        )
        submit_preview = {
            "adapter_name": "browser_session",
            "action": "click_text",
            "label": submit_label,
            "parameters": submit_parameters,
            "window_title_hint": str(submit_parameters.get("window_title_hint") or ""),
            "navigation_target": str(submit_parameters.get("navigation_target") or ""),
            "semantic_target": {"target_role": "button"},
        }
        pending = self._store_pending(submit_request, submit_preview)
        evidence["pending_action"] = {
            "kind": "registration_submit_confirmation",
            "adapter_name": "browser_session",
            "action": "click_text",
            "target": submit_label,
            "confirmation_token": pending.confirmation_token,
        }
        output = dict(output)
        output["evidence"] = evidence
        output["detail"] = str(
            output.get("detail")
            or "Registration form fields filled; submit is pending confirmation."
        )
        return output

    def _last_completed_registration_field_evidence(self, evidence: dict[str, Any]) -> dict[str, Any]:
        timeline = evidence.get("timeline")
        if not isinstance(timeline, list):
            return {}
        for item in reversed(timeline):
            if not isinstance(item, dict) or str(item.get("status") or "") != "completed":
                continue
            field_evidence = item.get("evidence")
            return dict(field_evidence or {}) if isinstance(field_evidence, dict) else {}
        return {}

    def _read_pending(self) -> list[PendingToolConfirmation]:
        if not self.pending_path.exists():
            return []
        try:
            payload = json.loads(self.pending_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return []
        items = payload.get("items", []) if isinstance(payload, dict) else []
        pending: list[PendingToolConfirmation] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            request_payload = item.get("request") or {}
            pending.append(
                PendingToolConfirmation(
                    confirmation_token=str(item.get("confirmation_token") or ""),
                    created_at=str(item.get("created_at") or self._now()),
                    adapter_name=str(item.get("adapter_name") or ""),
                    action=str(item.get("action") or ""),
                    target=item.get("target"),
                    request=ToolActionRequest(
                        adapter_name=str(request_payload.get("adapter_name") or ""),
                        action=str(request_payload.get("action") or ""),
                        target=request_payload.get("target"),
                        parameters=dict(request_payload.get("parameters") or {}),
                        dry_run=bool(request_payload.get("dry_run", False)),
                        confirmed=bool(request_payload.get("confirmed", False)),
                        policy_approved=bool(request_payload.get("policy_approved", False)),
                        confirmation_token=request_payload.get("confirmation_token"),
                        timeout_seconds=request_payload.get("timeout_seconds"),
                    ),
                    preview=dict(item.get("preview") or {}),
                )
            )
        return pending

    def _write_pending(self, items: list[PendingToolConfirmation]) -> None:
        self.pending_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": self._now(),
            "items": [asdict(item) for item in items],
        }
        self.pending_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _write_result(
        self,
        result: ToolActionResult,
        *,
        request: ToolActionRequest | None = None,
        contract: ToolAdapterContract | None = None,
    ) -> dict[str, Any]:
        payload = asdict(result)
        if request is not None:
            payload["task_request"] = request.to_task_request(task_id=result.request_id, contract=contract).as_dict()
            self._redact_sensitive_task_request_payload(payload["task_request"])
        payload["task_result"] = result.to_task_result(contract=contract, path=str(self.latest_path)).as_dict()
        self.latest_path.parent.mkdir(parents=True, exist_ok=True)
        self.latest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._write_desktop_safety_audit(payload, request=request)
        payload["path"] = str(self.latest_path)
        return payload

    def _redact_sensitive_task_request_payload(self, task_request: dict[str, Any]) -> None:
        if str(task_request.get("capability") or "").strip() != "browser_session.fill_form":
            return
        parameters = task_request.get("parameters")
        if not isinstance(parameters, dict):
            return
        fields = parameters.get("fields") or parameters.get("form_fields")
        if not isinstance(fields, list):
            return
        for field in fields:
            if not isinstance(field, dict):
                continue
            if str(field.get("type") or "").strip().lower() == "password" and str(field.get("value") or ""):
                field["value"] = "[redacted]"
            if str(field.get("type") or "").strip().lower() == "password" and str(field.get("text") or ""):
                field["text"] = "[redacted]"

    def _write_desktop_safety_audit(
        self,
        payload: dict[str, Any],
        *,
        request: ToolActionRequest | None,
    ) -> None:
        evidence = (((payload.get("output") or {}).get("evidence")) or {}) if isinstance(payload, dict) else {}
        if not isinstance(evidence, dict):
            return
        safety_event = str(evidence.get("safety_event") or "").strip()
        if safety_event not in DESKTOP_SAFETY_EVENTS:
            return
        adapter_name = str(payload.get("adapter_name") or getattr(request, "adapter_name", "") or "").strip()
        action = str(payload.get("action") or getattr(request, "action", "") or "").strip()
        target = payload.get("target") if isinstance(payload, dict) else None
        summary = str(payload.get("detail") or "").strip()
        workflow = safety_event
        record_payload = {
            "status": str(payload.get("status") or "blocked").strip(),
            "detail": summary,
            "updated_at": str(payload.get("updated_at") or datetime.now(timezone.utc).isoformat()),
            "confirmation_required": True,
            "confirmed": bool(getattr(request, "confirmed", False)),
            "adapter_name": adapter_name,
            "action": action,
            "target": target,
            "safety_event": safety_event,
            "identity_mismatch": bool(evidence.get("identity_mismatch")),
            "context_pack": {
                "workflow": workflow,
                "status": str(payload.get("status") or "blocked").strip(),
                "summary": summary,
                "scope": {
                    "adapter_name": adapter_name,
                    "action": action,
                    "target": str(target or "").strip(),
                    "safety_event": safety_event,
                },
                "recommendations": self._desktop_safety_recommendations(safety_event),
            },
        }
        if bool(evidence.get("identity_mismatch")):
            record_payload["mismatch_field"] = str(evidence.get("mismatch_field") or "").strip()
            record_payload["preview_identity"] = {
                "process_id": int(evidence.get("preview_process_id") or 0),
                "window_handle": str(evidence.get("preview_window_handle") or "").strip(),
            }
            record_payload["execution_identity"] = {
                "process_id": int(evidence.get("execution_process_id") or 0),
                "window_handle": str(evidence.get("execution_window_handle") or "").strip(),
            }
        write_action_audit_record(
            records_dir=self.desktop_audit_dir,
            module_name="desktop_control",
            workflow=workflow,
            record_id=f"desktop-safety-{safety_event}-{str(payload.get('request_id') or 'unknown')}",
            recorded_at=str(payload.get("updated_at") or datetime.now(timezone.utc).isoformat()),
            payload=record_payload,
            risk_class="high" if safety_event in {"desktop_confirmation_expired", "desktop_session_detached"} else "medium",
        )

    def _desktop_safety_recommendations(self, safety_event: str) -> list[str]:
        if safety_event == "desktop_confirmation_expired":
            return ["Re-run the desktop action to capture a fresh confirmation preview."]
        if safety_event == "foreground_window_mismatch":
            return ["Refocus the intended window, then retry the desktop action with a fresh preview."]
        if safety_event == "desktop_session_detached":
            return ["Restore an attached desktop session before retrying the GUI action."]
        if safety_event == "ambiguous_target":
            return ["Add a stronger semantic hint such as nearby_text, target_role, ordinal, or disambiguation before retrying."]
        if safety_event == "target_not_visible":
            return ["Bring the target control into view or refresh the page state before retrying."]
        return ["Retry the desktop action after validating the current GUI state."]

    def _classify_adapter_failure(self, adapter_name: str, exc: Exception) -> str:
        message = str(exc).lower()
        if "timed out" in message or "timeout" in message:
            return "timeout"
        if "authorization failed" in message:
            return "permission_denied"
        if "window not found" in message or "process not found" in message or "not a valid" in message:
            return "verification_failed"
        if adapter_name in {"web_browser", "gui", "google_drive", "gmail"} and (
            "refused" in message
            or "connect" in message
            or "url" in message
            or "http " in message
            or "request failed" in message
        ):
            return "external_service"
        return "tool_unavailable"

    def _execute_external_skill_if_available(self, request: ToolActionRequest) -> dict[str, Any] | None:
        capability = _EXTERNAL_CONNECTOR_CAPABILITIES.get((request.adapter_name, request.action))
        if capability is None:
            return None
        registry = SkillRepoRegistry()
        registered = registry.resolve_capability(capability)
        if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
            return None
        skill = load_local_plugin_skill(registered)
        task_request = TaskRequest(
            task_id=self._request_id(),
            task_type=capability,
            capability=capability,
            target=request.target,
            parameters={
                **dict(request.parameters or {}),
                "state_dir": str(self.state_dir),
            },
            risk_class="read_only",
            dry_run=request.dry_run,
            confirmed=bool(request.confirmed or request.policy_approved),
        )
        result = skill.execute(task_request)
        payload = dict((result.artifacts or {}).get("result") or {})
        if "status" not in payload:
            payload["status"] = result.status
        if "detail" not in payload and result.detail:
            payload["detail"] = result.detail
        return payload

    def _request_id(self) -> str:
        return f"tool-{uuid4().hex[:12]}"

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()
