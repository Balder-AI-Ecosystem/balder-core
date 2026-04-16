from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ecosystem.config import get_settings
from ecosystem.connectors import ConnectorsModule, GoogleWorkspaceConnectorManager
from ecosystem.contracts import TaskRequest, TaskResult
from ecosystem.execution.browser_module import BrowserAutomationModule
from ecosystem.execution.browser_extension import BrowserExtensionBridge
from ecosystem.execution.browser_debug import BrowserDebugBridge
from ecosystem.execution.gui_broker import GuiBrokerClient
from ecosystem.execution.vision_inspector import ScreenshotVisionInspector
from ecosystem.observability.audit import write_action_audit_record
from ecosystem.registry import ModuleManifestRegistry, ToolAdapterContract, ToolAdapterRegistry


TOOL_STATUSES = {"preview", "awaiting_confirmation", "completed", "blocked", "failed"}
GUI_ACTIONS = {
    "open_path",
    "launch_process",
    "list_windows",
    "capture_screen",
    "send_keys",
    "activate_window",
    "click_point",
    "ocr_image",
    "terminate_process",
}
BROWSER_ACTIONS = {"fetch", "open_url"}
BROWSER_SESSION_ACTIONS = {"observe_page", "type_text", "click_text", "fill_field"}
GOOGLE_DRIVE_ACTIONS = {"list_files", "get_file"}
GMAIL_ACTIONS = {"list_labels", "list_messages", "get_message"}
WINDOWED_BROWSER_EXECUTABLES = {"msedge", "chrome", "firefox", "brave", "browser", "opera", "coccoc"}
DESKTOP_SAFETY_EVENTS = {
    "desktop_confirmation_expired",
    "desktop_session_detached",
    "foreground_window_mismatch",
    "ambiguous_target",
    "target_not_visible",
}


def _with_desktop_safety_event(
    evidence: dict[str, Any] | None,
    *,
    safety_event: str,
) -> dict[str, Any]:
    payload = dict(evidence or {})
    if safety_event in DESKTOP_SAFETY_EVENTS:
        payload["safety_event"] = safety_event
    return payload


def _tool_capability_name(adapter_name: str, action: str) -> str:
    return f"{str(adapter_name or '').strip().lower()}.{str(action or '').strip().lower()}"


@dataclass
class ToolActionRequest:
    adapter_name: str
    action: str
    target: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    dry_run: bool = False
    confirmed: bool = False
    policy_approved: bool = False
    confirmation_token: str | None = None
    timeout_seconds: int | None = None

    def to_task_request(
        self,
        *,
        task_id: str,
        contract: ToolAdapterContract | None = None,
        trace_id: str | None = None,
        session_id: str | None = None,
        workflow_id: str | None = None,
        priority: str = "normal",
    ) -> TaskRequest:
        return TaskRequest(
            task_id=task_id,
            task_type=_tool_capability_name(self.adapter_name, self.action),
            capability=_tool_capability_name(self.adapter_name, self.action),
            target=self.target,
            parameters=dict(self.parameters or {}),
            priority=priority,
            risk_class=str(contract.risk_class if contract is not None else "read_only"),
            dry_run=self.dry_run,
            confirmed=bool(self.confirmed or self.policy_approved),
            trace_id=trace_id,
            session_id=session_id,
            workflow_id=workflow_id,
        )


@dataclass
class PendingToolConfirmation:
    confirmation_token: str
    created_at: str
    adapter_name: str
    action: str
    target: str | None
    request: ToolActionRequest
    preview: dict[str, Any]


@dataclass
class ToolActionResult:
    request_id: str
    updated_at: str
    adapter_name: str
    action: str
    target: str | None
    status: str
    detail: str
    dry_run: bool
    confirmed: bool
    policy_approved: bool
    requires_confirmation: bool
    confirmation_token: str | None = None
    failure_category: str | None = None
    preview: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    path: str | None = None

    def to_task_result(
        self,
        *,
        contract: ToolAdapterContract | None = None,
        path: str | None = None,
    ) -> TaskResult:
        artifacts: dict[str, Any] = {}
        if self.preview:
            artifacts["preview"] = dict(self.preview)
        if self.output:
            artifacts["output"] = dict(self.output)
        if self.confirmation_token:
            artifacts["confirmation_token"] = self.confirmation_token
        if path:
            artifacts["path"] = path
        next_actions: list[str] = []
        if self.status == "awaiting_confirmation" and self.confirmation_token:
            next_actions.append("confirm_with_token")
        return TaskResult(
            task_id=self.request_id,
            status=self.status,
            detail=self.detail,
            failure_category=self.failure_category,
            artifacts=artifacts,
            evidence=dict((self.output or {}).get("evidence") or {}),
            next_actions=next_actions,
            module_name=self.adapter_name,
            capability=_tool_capability_name(self.adapter_name, self.action),
        )


class ToolAdapterRuntime:
    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        raise NotImplementedError

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        raise NotImplementedError


class BrowserToolAdapter(ToolAdapterRuntime):
    def __init__(
        self,
        *,
        extension_bridge: BrowserExtensionBridge | None = None,
        debug_bridge: BrowserDebugBridge | None = None,
    ) -> None:
        settings = get_settings()
        self.extension_bridge = extension_bridge or BrowserExtensionBridge(
            state_dir=settings.state_dir,
            root_dir=settings.root_dir,
        )
        self.debug_bridge = debug_bridge or BrowserDebugBridge(
            state_dir=settings.state_dir,
            root_dir=settings.root_dir,
        )

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in BROWSER_ACTIONS:
            raise ValueError(f"Unsupported browser action: {action}")
        target = str(request.target or "").strip()
        if not target:
            raise ValueError("Browser target is required")
        normalized = self._normalize_target(target)
        return {
            "adapter_name": "web_browser",
            "action": action,
            "target": target,
            "normalized_target": normalized["normalized_target"],
            "target_kind": normalized["target_kind"],
            "resolved_path": normalized.get("resolved_path"),
        }

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = self.preview(request)
        action = preview["action"]
        timeout_seconds = max(1, int(request.timeout_seconds or 30))
        if action == "fetch":
            return self._fetch(preview, timeout_seconds=timeout_seconds)
        if action == "open_url":
            open_result = self._open_url(str(preview["normalized_target"]))
            evidence = {
                "opened": bool(open_result["opened"]),
                "url": preview["normalized_target"],
                "launcher": open_result["launcher"],
            }
            evidence.update(dict(open_result.get("evidence") or {}))
            if open_result.get("pid") is not None:
                evidence["pid"] = open_result["pid"]
            if open_result.get("command") is not None:
                evidence["command"] = open_result["command"]
            return {
                "status": "completed",
                "detail": f"Browser open request issued via {open_result['launcher']}.",
                "evidence": evidence,
            }
        raise ValueError(f"Unsupported browser action: {action}")

    def _open_url(self, target: str) -> dict[str, Any]:
        extension_result = self.extension_bridge.open_url(target, timeout_seconds=20)
        if extension_result is not None:
            evidence = dict(extension_result.get("evidence") or {})
            return {
                "opened": True,
                "launcher": "browser_extension",
                "pid": extension_result.get("pid") or evidence.get("pid"),
                "command": extension_result.get("command") or [],
                "evidence": evidence,
            }
        debug_result = self.debug_bridge.open_url(target, timeout_seconds=20)
        if debug_result is not None:
            evidence = dict(debug_result.get("evidence") or {})
            return {
                "opened": True,
                "launcher": "browser_debug",
                "pid": debug_result.get("pid") or evidence.get("pid"),
                "command": debug_result.get("command") or [],
                "evidence": evidence,
            }
        browser_process = self._try_launch_windows_browser(target)
        if browser_process is not None:
            return browser_process
        if os.name == "nt" and hasattr(os, "startfile"):
            try:
                os.startfile(target)  # type: ignore[attr-defined]
                return {"opened": True, "launcher": "windows_shell"}
            except OSError:
                pass
        opened = webbrowser.open(target, new=1, autoraise=True)
        return {"opened": bool(opened), "launcher": "webbrowser"}

    def _try_launch_windows_browser(self, target: str) -> dict[str, Any] | None:
        if os.name != "nt":
            return None
        for executable, args in self._windows_browser_candidates(target):
            if not Path(executable).exists():
                continue
            process = subprocess.Popen([executable, *args], cwd=str(get_settings().root_dir))
            return {
                "opened": True,
                "launcher": "browser_process",
                "pid": process.pid,
                "command": [executable, *args],
            }
        return None

    def _windows_browser_candidates(self, target: str) -> list[tuple[str, list[str]]]:
        local_appdata = Path(os.getenv("LOCALAPPDATA", ""))
        program_files = Path(os.getenv("ProgramFiles", ""))
        program_files_x86 = Path(os.getenv("ProgramFiles(x86)", ""))
        return [
            (str(program_files / "CocCoc" / "Browser" / "Application" / "browser.exe"), ["--new-window", target]),
            (str(local_appdata / "CocCoc" / "Browser" / "Application" / "browser.exe"), ["--new-window", target]),
            (str(program_files_x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe"), ["--new-window", target]),
            (str(program_files / "Microsoft" / "Edge" / "Application" / "msedge.exe"), ["--new-window", target]),
            (str(local_appdata / "Google" / "Chrome" / "Application" / "chrome.exe"), ["--new-window", target]),
            (str(program_files / "Google" / "Chrome" / "Application" / "chrome.exe"), ["--new-window", target]),
            (str(program_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe"), ["--new-window", target]),
            (str(program_files / "Mozilla Firefox" / "firefox.exe"), ["-new-window", target]),
            (str(local_appdata / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"), ["--new-window", target]),
            (str(program_files / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"), ["--new-window", target]),
        ]

    def _fetch(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        normalized_target = str(preview["normalized_target"])
        target_kind = str(preview["target_kind"])
        if target_kind == "file":
            path = Path(str(preview["resolved_path"]))
            text = path.read_text(encoding="utf-8", errors="replace")
            source = path.as_uri()
        else:
            try:
                with urllib.request.urlopen(normalized_target, timeout=timeout_seconds) as response:
                    text = response.read(200000).decode("utf-8", errors="replace")
            except urllib.error.URLError as exc:
                raise RuntimeError(f"Browser fetch failed: {exc.reason}") from exc
            source = normalized_target
        title = self._extract_title(text)
        snippet = self._extract_snippet(text)
        content_text = self._extract_plain_text(text, limit=12000)
        return {
            "status": "completed",
            "detail": "Browser fetch completed.",
            "evidence": {
                "source": source,
                "title": title,
                "snippet": snippet,
                "content_text": content_text,
                "content_length": len(text),
            },
        }

    def _normalize_target(self, target: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme in {"http", "https", "file"}:
            if parsed.scheme == "file":
                path = Path(urllib.request.url2pathname(parsed.path))
                return {
                    "normalized_target": target,
                    "target_kind": "file",
                    "resolved_path": str(path),
                }
            return {"normalized_target": target, "target_kind": "url"}
        path = Path(target).expanduser()
        if path.exists():
            return {
                "normalized_target": path.resolve().as_uri(),
                "target_kind": "file",
                "resolved_path": str(path.resolve()),
            }
        raise ValueError(f"Browser target is not a valid URL or existing file: {target}")

    def _extract_title(self, text: str) -> str | None:
        match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            return None
        return re.sub(r"\s+", " ", match.group(1)).strip() or None

    def _extract_snippet(self, text: str, *, limit: int = 200) -> str:
        plain = self._extract_plain_text(text, limit=max(limit, 200))
        return plain[:limit]

    def _extract_plain_text(self, text: str, *, limit: int = 12000) -> str:
        without_scripts = re.sub(r"<script.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
        without_styles = re.sub(r"<style.*?</style>", " ", without_scripts, flags=re.IGNORECASE | re.DOTALL)
        plain = re.sub(r"<[^>]+>", " ", without_styles)
        collapsed = re.sub(r"\s+", " ", plain).strip()
        return collapsed[:limit]


class GoogleDriveToolAdapter(ToolAdapterRuntime):
    def __init__(self, *, connector_manager: GoogleWorkspaceConnectorManager | None = None) -> None:
        settings = get_settings()
        self.connector_manager = connector_manager or GoogleWorkspaceConnectorManager(state_dir=settings.state_dir)

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in GOOGLE_DRIVE_ACTIONS:
            raise ValueError(f"Unsupported google_drive action: {action}")
        status = self.connector_manager.status("google_drive")
        parameters = dict(request.parameters or {})
        preview: dict[str, Any] = {
            "adapter_name": "google_drive",
            "action": action,
            "target": request.target,
            "connector_status": status.status,
            "auth_status": status.auth_status,
            "credentials_path": status.credentials_path,
            "token_path": status.token_path,
        }
        if action == "list_files":
            preview["query"] = str(parameters.get("query") or "").strip() or "trashed=false"
            preview["page_size"] = max(1, min(int(parameters.get("page_size") or 10), 100))
            return preview
        file_id = str(request.target or parameters.get("file_id") or "").strip()
        if not file_id:
            raise ValueError("google_drive get_file requires a file_id target")
        preview["file_id"] = file_id
        return preview

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = self.preview(request)
        timeout_seconds = max(1, int(request.timeout_seconds or 30))
        action = str(preview["action"] or "")
        if action == "list_files":
            payload = self.connector_manager.drive_list_files(
                query=str(preview.get("query") or ""),
                page_size=int(preview.get("page_size") or 10),
                timeout_seconds=timeout_seconds,
            )
            return {
                "status": "completed",
                "detail": f"Google Drive list_files completed with {len(payload['files'])} item(s).",
                "evidence": payload,
            }
        payload = self.connector_manager.drive_get_file(
            str(preview.get("file_id") or ""),
            timeout_seconds=timeout_seconds,
        )
        return {
            "status": "completed",
            "detail": f"Google Drive get_file completed for `{payload.get('name') or preview.get('file_id')}`.",
            "evidence": payload,
        }


class GmailToolAdapter(ToolAdapterRuntime):
    def __init__(self, *, connector_manager: GoogleWorkspaceConnectorManager | None = None) -> None:
        settings = get_settings()
        self.connector_manager = connector_manager or GoogleWorkspaceConnectorManager(state_dir=settings.state_dir)

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in GMAIL_ACTIONS:
            raise ValueError(f"Unsupported gmail action: {action}")
        status = self.connector_manager.status("gmail")
        parameters = dict(request.parameters or {})
        preview: dict[str, Any] = {
            "adapter_name": "gmail",
            "action": action,
            "target": request.target,
            "connector_status": status.status,
            "auth_status": status.auth_status,
            "credentials_path": status.credentials_path,
            "token_path": status.token_path,
        }
        if action == "list_labels":
            return preview
        if action == "list_messages":
            preview["query"] = str(parameters.get("query") or "").strip()
            preview["max_results"] = max(1, min(int(parameters.get("max_results") or 10), 100))
            return preview
        message_id = str(request.target or parameters.get("message_id") or "").strip()
        if not message_id:
            raise ValueError("gmail get_message requires a message_id target")
        preview["message_id"] = message_id
        preview["format"] = str(parameters.get("format") or "metadata").strip() or "metadata"
        return preview

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = self.preview(request)
        timeout_seconds = max(1, int(request.timeout_seconds or 30))
        action = str(preview["action"] or "")
        if action == "list_labels":
            payload = self.connector_manager.gmail_list_labels(timeout_seconds=timeout_seconds)
            return {
                "status": "completed",
                "detail": f"Gmail list_labels completed with {len(payload['labels'])} label(s).",
                "evidence": payload,
            }
        if action == "list_messages":
            payload = self.connector_manager.gmail_list_messages(
                query=str(preview.get("query") or ""),
                max_results=int(preview.get("max_results") or 10),
                timeout_seconds=timeout_seconds,
            )
            return {
                "status": "completed",
                "detail": f"Gmail list_messages completed with {len(payload['messages'])} message stub(s).",
                "evidence": payload,
            }
        payload = self.connector_manager.gmail_get_message(
            str(preview.get("message_id") or ""),
            format=str(preview.get("format") or "metadata"),
            timeout_seconds=timeout_seconds,
        )
        return {
            "status": "completed",
            "detail": f"Gmail get_message completed for `{preview.get('message_id')}`.",
            "evidence": payload,
        }


class BrowserSessionToolAdapter(ToolAdapterRuntime):
    def __init__(
        self,
        *,
        outputs_dir: Path,
        state_dir: Path | None = None,
        browser_adapter: BrowserToolAdapter | None = None,
        gui_adapter: "GuiToolAdapter | None" = None,
        inspector: ScreenshotVisionInspector | None = None,
        extension_bridge: BrowserExtensionBridge | None = None,
        debug_bridge: BrowserDebugBridge | None = None,
    ) -> None:
        self.outputs_dir = outputs_dir
        self.state_dir = state_dir or get_settings().state_dir
        self.extension_bridge = extension_bridge or BrowserExtensionBridge(
            state_dir=self.state_dir,
            root_dir=get_settings().root_dir,
        )
        self.debug_bridge = debug_bridge or BrowserDebugBridge(
            state_dir=self.state_dir,
            root_dir=get_settings().root_dir,
        )
        self.browser_adapter = browser_adapter or BrowserToolAdapter(
            extension_bridge=self.extension_bridge,
            debug_bridge=self.debug_bridge,
        )
        self.gui_adapter = gui_adapter or GuiToolAdapter(outputs_dir=outputs_dir, state_dir=self.state_dir)
        self.inspector = inspector or ScreenshotVisionInspector()

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in BROWSER_SESSION_ACTIONS:
            raise ValueError(f"Unsupported browser_session action: {action}")
        parameters = dict(request.parameters or {})
        preview: dict[str, Any] = {
            "adapter_name": "browser_session",
            "action": action,
            "target": request.target,
            "parameters": parameters,
        }
        if action == "observe_page":
            target = str(request.target or "").strip()
            if not target:
                raise ValueError("browser_session observe_page requires a target URL or file path")
            normalized = self.browser_adapter._normalize_target(target)
            preview["target"] = normalized["normalized_target"]
            preview["target_kind"] = normalized["target_kind"]
            preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("title") or "").strip()
            preview["goal"] = str(parameters.get("goal") or "").strip()
            return preview
        if action == "type_text":
            window_title = str(request.target or parameters.get("window_title") or "").strip()
            text = str(parameters.get("text") or parameters.get("keys") or "").strip()
            if not window_title:
                raise ValueError("browser_session type_text requires a window title target")
            if not text:
                raise ValueError("browser_session type_text requires text")
            preview["window_title"] = window_title
            preview["text"] = text
            preview["submit"] = bool(parameters.get("submit"))
            if (not request.policy_approved and not request.confirmed) or (
                request.confirmed and bool(request.confirmation_token)
            ):
                selected_window = self._pick_browser_window(self._browser_windows(timeout_seconds=5), hint=window_title)
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
            return preview
        if action == "fill_field":
            label = str(request.target or parameters.get("label") or "").strip()
            value = str(parameters.get("value") or parameters.get("text") or "").strip()
            if not label:
                raise ValueError("browser_session fill_field requires a visible field label target")
            if not value:
                raise ValueError("browser_session fill_field requires a value")
            navigation_target = str(parameters.get("navigation_target") or "").strip()
            if navigation_target:
                normalized = self.browser_adapter._normalize_target(navigation_target)
                preview["navigation_target"] = normalized["normalized_target"]
            preview["label"] = label
            preview["value"] = value
            preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("window_title") or "").strip()
            preview["clear_first"] = bool(parameters.get("clear_first", True))
            preview["submit"] = bool(parameters.get("submit"))
            preview["semantic_target"] = self._semantic_target_hints(parameters)
            preview["goal"] = str(
                parameters.get("goal")
                or f"Locate the visible input field or form control associated with `{label}`."
            ).strip()
            if (not request.policy_approved and not request.confirmed) or (
                request.confirmed and bool(request.confirmation_token)
            ):
                selected_window = self._pick_browser_window(
                    self._browser_windows(timeout_seconds=5),
                    hint=str(preview.get("window_title_hint") or ""),
                )
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
            return preview
        label = str(request.target or parameters.get("label") or "").strip()
        if not label:
            raise ValueError("browser_session click_text requires a visible label target")
        navigation_target = str(parameters.get("navigation_target") or "").strip()
        if navigation_target:
            normalized = self.browser_adapter._normalize_target(navigation_target)
            preview["navigation_target"] = normalized["normalized_target"]
        preview["label"] = label
        preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("window_title") or "").strip()
        preview["semantic_target"] = self._semantic_target_hints(parameters)
        preview["goal"] = str(parameters.get("goal") or f"Locate the visible control or text `{label}` and return its approximate click point.").strip()
        if (not request.policy_approved and not request.confirmed) or (
            request.confirmed and bool(request.confirmation_token)
        ):
            selected_window = self._pick_browser_window(
                self._browser_windows(timeout_seconds=5),
                hint=str(preview.get("window_title_hint") or ""),
            )
            if selected_window is not None:
                preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
        return preview

    @staticmethod
    def _semantic_target_hints(parameters: dict[str, Any]) -> dict[str, Any]:
        hints: dict[str, Any] = {}
        for key in ("target_role", "nearby_text", "ordinal", "disambiguation", "expected_text"):
            value = parameters.get(key)
            if value is not None and str(value).strip():
                hints[key] = str(value).strip()
        return hints

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = getattr(request, "_preview", None)
        if not isinstance(preview, dict):
            preview = self.preview(request)
        action = str(preview["action"])
        timeout_seconds = max(1, int(request.timeout_seconds or 45))
        if action == "observe_page":
            return self._observe_page(preview, timeout_seconds=timeout_seconds)
        if action == "type_text":
            return self._type_text(preview, timeout_seconds=timeout_seconds)
        if action == "click_text":
            return self._click_text(preview, timeout_seconds=timeout_seconds)
        if action == "fill_field":
            return self._fill_field(preview, timeout_seconds=timeout_seconds)
        raise ValueError(f"Unsupported browser_session action: {action}")

    def _observe_page(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        target = str(preview["target"] or "").strip()
        goal = str(preview.get("goal") or "").strip() or "Describe the visible browser page."
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        extension_result = self.extension_bridge.observe_page(
            target_url=target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if extension_result is not None:
            return extension_result
        cdp_result = self.debug_bridge.observe_page(
            target_url=target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if cdp_result is not None:
            return cdp_result
        navigation = self.browser_adapter.execute(
            ToolActionRequest(
                adapter_name="web_browser",
                action="open_url",
                target=target,
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        time.sleep(2.0)
        windows = self._browser_windows(timeout_seconds=timeout_seconds)
        selected_window = self._pick_browser_window(windows, hint=window_title_hint or self._default_window_hint(target))
        desktop_session_attached = bool(windows)
        if selected_window is not None:
            self._activate_window(selected_window.get("window_title") or "", timeout_seconds=timeout_seconds)
            time.sleep(0.5)
        capture = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="capture_screen",
                parameters={"max_width": 1440, "max_height": 900},
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "status": str(capture.get("status") or "failed"),
                "detail": str(capture.get("detail") or "Browser session capture failed."),
                "evidence": {
                    "target": target,
                    "navigation": (navigation.get("evidence") or {}),
                },
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = str((((capture.get("evidence") or {}).get("screenshot_path")) or "")).strip()
        inspection = self.inspector.describe_screen(
            image_path=Path(screenshot_path),
            goal=goal,
            context=(
                f"Expected target: {target}. "
                f"Window hint: {window_title_hint or self._default_window_hint(target) or 'n/a'}."
            ),
        )
        if not bool(inspection.get("supported")):
            ocr_result = self._ocr_screenshot(Path(screenshot_path), timeout_seconds=timeout_seconds)
            ocr_text = str(ocr_result.get("text") or "").strip()
            if not ocr_text:
                detail = str(
                    inspection.get("detail")
                    or ocr_result.get("detail")
                    or "Vision inspection and OCR are not available."
                )
                if not desktop_session_attached:
                    detail = (
                        "No visible browser window could be enumerated for this process. "
                        "The GUI runtime is likely not attached to the active desktop session."
                    )
                return {
                    "status": "blocked",
                    "detail": detail,
                    "evidence": _with_desktop_safety_event(
                        {
                            "target": target,
                            "screenshot_path": screenshot_path,
                            "navigation": (navigation.get("evidence") or {}),
                            "window_count": len(windows),
                            "window_title": str((selected_window or {}).get("window_title") or ""),
                            "desktop_session_attached": desktop_session_attached,
                        },
                        safety_event=(
                            "desktop_session_detached" if not desktop_session_attached else "target_not_visible"
                        ),
                    ),
                    "failure_category": "verification_failed",
                }
            inspection = {
                "summary": "",
                "visible_text": ocr_text,
                "key_points": [],
                "page_hint": str((selected_window or {}).get("window_title") or self._default_window_hint(target)),
                "visible": True,
                "confidence": float(ocr_result.get("confidence") or 0.6),
                "model": str(ocr_result.get("engine") or "windows_ocr"),
            }
        return {
            "status": "completed",
            "detail": "Browser session observation completed.",
            "evidence": {
                "target": target,
                "navigation": (navigation.get("evidence") or {}),
                "window_count": len(windows),
                "window_title": str((selected_window or {}).get("window_title") or ""),
                "desktop_session_attached": desktop_session_attached,
                "screenshot_path": screenshot_path,
                "summary": str(inspection.get("summary") or ""),
                "visible_text": str(inspection.get("visible_text") or ""),
                "key_points": list(inspection.get("key_points") or []),
                "page_hint": str(inspection.get("page_hint") or ""),
                "visible": bool(inspection.get("visible")),
                "confidence": float(inspection.get("confidence") or 0.0),
                "model": str(inspection.get("model") or ""),
            },
        }

    def _type_text(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        window_title = str(preview["window_title"] or "").strip()
        text = str(preview["text"] or "").strip()
        submit = bool(preview.get("submit"))
        keys = f"{text}{{ENTER}}" if submit else text
        result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="send_keys",
                target=window_title,
                parameters={
                    "keys": keys,
                    "pause_ms": 350,
                    "allow_active_window_fallback": False,
                    "require_target_match": True,
                    "expected_process_id": int(preview.get("expected_process_id") or 0),
                    "expected_window_handle": str(preview.get("expected_window_handle") or "").strip(),
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        return {
            "status": str(result.get("status") or "failed"),
            "detail": str(result.get("detail") or "Browser session typing failed."),
            "evidence": {
                **dict(result.get("evidence") or {}),
                "submitted": submit,
            },
            "failure_category": result.get("failure_category"),
        }

    def _click_text(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        label = str(preview["label"] or "").strip()
        navigation_target = str(preview.get("navigation_target") or "").strip()
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        extension_result = self.extension_bridge.click_text(
            label=label,
            target_url=navigation_target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if extension_result is not None:
            return extension_result
        cdp_result = self.debug_bridge.click_text(
            label=label,
            target_url=navigation_target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if cdp_result is not None:
            return cdp_result
        locate_state = self._locate_browser_target(
            target_label=label,
            navigation_target=navigation_target,
            window_title_hint=window_title_hint,
            locate_context=self._target_locate_context(
                base_context="Browser window hint: {window_hint}.",
                semantic_target=dict(preview.get("semantic_target") or {}),
            ),
            timeout_seconds=timeout_seconds,
        )
        navigation = locate_state["navigation"]
        selected_window = locate_state["selected_window"]
        capture = locate_state["capture"]
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "status": str(capture.get("status") or "failed"),
                "detail": str(capture.get("detail") or "Browser session capture failed."),
                "evidence": {"label": label, "navigation": (navigation or {}).get("evidence") or {}},
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = str(locate_state.get("screenshot_path") or "").strip()
        location = dict(locate_state.get("location") or {})
        locate_attempts = int(locate_state.get("locate_attempts") or 1)
        if not bool(location.get("supported")):
            return {
                "status": "blocked",
                "detail": str(location.get("detail") or "Vision locate is not available."),
                "evidence": _with_desktop_safety_event(
                    {
                        "label": label,
                        "navigation": (navigation or {}).get("evidence") or {},
                        "screenshot_path": screenshot_path,
                        "locate_attempts": locate_attempts,
                    },
                    safety_event="target_not_visible",
                ),
                "failure_category": "verification_failed",
            }
        if not bool(location.get("found")):
            return {
                "status": "blocked",
                "detail": f"Could not locate a clickable target for `{label}`.",
                "evidence": _with_desktop_safety_event(
                    {
                        "label": label,
                        "navigation": (navigation or {}).get("evidence") or {},
                        "screenshot_path": screenshot_path,
                        "confidence": float(location.get("confidence") or 0.0),
                        "reason": str(location.get("reason") or ""),
                        "locate_attempts": locate_attempts,
                    },
                    safety_event="target_not_visible",
                ),
                "failure_category": "verification_failed",
            }
        ambiguity = self._ambiguous_target_block(
            label=label,
            navigation=navigation,
            screenshot_path=screenshot_path,
            location=location,
            locate_attempts=locate_attempts,
            semantic_target=dict(preview.get("semantic_target") or {}),
        )
        if ambiguity is not None:
            return ambiguity
        capture_evidence = dict(capture.get("evidence") or {})
        scale = float(capture_evidence.get("scale") or 1.0)
        click_x = int(location.get("x") or 0)
        click_y = int(location.get("y") or 0)
        if scale > 0 and scale < 1.0:
            click_x = int(round(click_x / scale))
            click_y = int(round(click_y / scale))
        expected_window_title = str((selected_window or {}).get("window_title") or window_title_hint).strip()
        expected_process_id = int((selected_window or {}).get("process_id") or (selected_window or {}).get("id") or 0)
        expected_window_handle = str((selected_window or {}).get("window_handle") or "").strip()
        click_result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="click_point",
                parameters={
                    "x": click_x,
                    "y": click_y,
                    "expected_window_title": expected_window_title,
                    "require_target_match": bool(expected_window_title),
                    "expected_process_id": expected_process_id,
                    "expected_window_handle": expected_window_handle,
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        post_action = self._observe_post_action(
            before_screenshot_path=Path(screenshot_path),
            goal=f"Describe the visible browser page after clicking `{label}`.",
            context=(
                f"Clicked label: {label}. "
                f"Browser window hint: {window_title_hint or str((selected_window or {}).get('window_title') or 'n/a')}."
            ),
            default_page_hint=str((selected_window or {}).get("window_title") or window_title_hint or self._default_window_hint(navigation_target)),
            timeout_seconds=timeout_seconds,
        )
        return {
            "status": str(click_result.get("status") or "failed"),
            "detail": str(click_result.get("detail") or "Browser session click failed."),
            "evidence": {
                **dict(click_result.get("evidence") or {}),
                "label": label,
                "navigation": (navigation or {}).get("evidence") or {},
                "screenshot_path": screenshot_path,
                "capture_scale": scale,
                "confidence": float(location.get("confidence") or 0.0),
                "reason": str(location.get("reason") or ""),
                "matched_text": str(location.get("matched_text") or ""),
                "element_role": str(location.get("element_role") or ""),
                "alternatives": list(location.get("alternatives") or []),
                "semantic_target": dict(preview.get("semantic_target") or {}),
                "locate_attempts": locate_attempts,
                "window_title": str((selected_window or {}).get("window_title") or ""),
                "process_id": expected_process_id,
                "window_handle": expected_window_handle,
                "post_action": post_action,
            },
            "failure_category": click_result.get("failure_category"),
        }

    def _fill_field(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        label = str(preview["label"] or "").strip()
        value = str(preview["value"] or "").strip()
        navigation_target = str(preview.get("navigation_target") or "").strip()
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        clear_first = bool(preview.get("clear_first", True))
        submit = bool(preview.get("submit"))
        extension_result = self.extension_bridge.fill_field(
            label=label,
            value=value,
            target_url=navigation_target,
            title_hint=window_title_hint,
            submit=submit,
            timeout_seconds=timeout_seconds,
        )
        if extension_result is not None:
            return extension_result
        cdp_result = self.debug_bridge.fill_field(
            label=label,
            value=value,
            target_url=navigation_target,
            title_hint=window_title_hint,
            submit=submit,
            timeout_seconds=timeout_seconds,
        )
        if cdp_result is not None:
            return cdp_result
        locate_state = self._locate_browser_target(
            target_label=label,
            navigation_target=navigation_target,
            window_title_hint=window_title_hint,
            locate_context=self._target_locate_context(
                base_context=(
                f"Locate the visible field or control associated with `{label}`. "
                "Browser window hint: {window_hint}."
                ),
                semantic_target=dict(preview.get("semantic_target") or {}),
            ),
            timeout_seconds=timeout_seconds,
        )
        navigation = locate_state["navigation"]
        windows = list(locate_state.get("windows") or [])
        selected_window = locate_state["selected_window"]
        capture = locate_state["capture"]
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "status": str(capture.get("status") or "failed"),
                "detail": str(capture.get("detail") or "Browser session capture failed."),
                "evidence": {"label": label, "navigation": (navigation or {}).get("evidence") or {}},
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = str(locate_state.get("screenshot_path") or "").strip()
        location = dict(locate_state.get("location") or {})
        locate_attempts = int(locate_state.get("locate_attempts") or 1)
        if not bool(location.get("supported")):
            return {
                "status": "blocked",
                "detail": str(location.get("detail") or "Vision locate is not available."),
                "evidence": _with_desktop_safety_event(
                    {
                        "label": label,
                        "navigation": (navigation or {}).get("evidence") or {},
                        "screenshot_path": screenshot_path,
                        "locate_attempts": locate_attempts,
                    },
                    safety_event="target_not_visible",
                ),
                "failure_category": "verification_failed",
            }
        if not bool(location.get("found")):
            return {
                "status": "blocked",
                "detail": f"Could not locate a fillable target for `{label}`.",
                "evidence": _with_desktop_safety_event(
                    {
                        "label": label,
                        "navigation": (navigation or {}).get("evidence") or {},
                        "screenshot_path": screenshot_path,
                        "confidence": float(location.get("confidence") or 0.0),
                        "reason": str(location.get("reason") or ""),
                        "locate_attempts": locate_attempts,
                    },
                    safety_event="target_not_visible",
                ),
                "failure_category": "verification_failed",
            }
        ambiguity = self._ambiguous_target_block(
            label=label,
            navigation=navigation,
            screenshot_path=screenshot_path,
            location=location,
            locate_attempts=locate_attempts,
            semantic_target=dict(preview.get("semantic_target") or {}),
        )
        if ambiguity is not None:
            return ambiguity
        capture_evidence = dict(capture.get("evidence") or {})
        click_x, click_y = self._screen_point_from_location(location, capture_evidence)
        expected_window_title = str((selected_window or {}).get("window_title") or window_title_hint).strip()
        expected_process_id = int((selected_window or {}).get("process_id") or (selected_window or {}).get("id") or 0)
        expected_window_handle = str((selected_window or {}).get("window_handle") or "").strip()
        click_result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="click_point",
                parameters={
                    "x": click_x,
                    "y": click_y,
                    "expected_window_title": expected_window_title,
                    "require_target_match": True,
                    "expected_process_id": expected_process_id,
                    "expected_window_handle": expected_window_handle,
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        if str(click_result.get("status") or "").strip() != "completed":
            return {
                "status": str(click_result.get("status") or "failed"),
                "detail": str(click_result.get("detail") or "Browser session click failed."),
                "evidence": {
                    **dict(click_result.get("evidence") or {}),
                    "label": label,
                    "navigation": (navigation or {}).get("evidence") or {},
                    "screenshot_path": screenshot_path,
                    "capture_scale": float(capture_evidence.get("scale") or 1.0),
                    "confidence": float(location.get("confidence") or 0.0),
                    "reason": str(location.get("reason") or ""),
                    "matched_text": str(location.get("matched_text") or ""),
                    "element_role": str(location.get("element_role") or ""),
                    "alternatives": list(location.get("alternatives") or []),
                    "semantic_target": dict(preview.get("semantic_target") or {}),
                    "locate_attempts": locate_attempts,
                    "window_title": str((selected_window or {}).get("window_title") or ""),
                },
                "failure_category": click_result.get("failure_category"),
            }
        keys = value
        if clear_first:
            keys = "^a{BACKSPACE}" + keys
        if submit:
            keys += "{ENTER}"
        window_title = str((selected_window or {}).get("window_title") or window_title_hint or self._default_window_hint(navigation_target)).strip()
        type_result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="send_keys",
                target=window_title,
                parameters={
                    "keys": keys,
                    "pause_ms": 350,
                    "allow_active_window_fallback": False,
                    "require_target_match": True,
                    "expected_process_id": expected_process_id,
                    "expected_window_handle": expected_window_handle,
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        post_action = self._observe_post_action(
            before_screenshot_path=Path(screenshot_path),
            goal=f"Describe the visible browser page after filling `{label}`.",
            context=(
                f"Filled field: {label}. "
                f"Value length: {len(value)}. "
                f"Browser window hint: {window_title_hint or str((selected_window or {}).get('window_title') or 'n/a')}."
            ),
            default_page_hint=str((selected_window or {}).get("window_title") or window_title),
            timeout_seconds=timeout_seconds,
        )
        return {
            "status": str(type_result.get("status") or "failed"),
            "detail": str(type_result.get("detail") or "Browser session fill failed."),
            "evidence": {
                **dict(type_result.get("evidence") or {}),
                "label": label,
                "value": value,
                "submitted": submit,
                "cleared_first": clear_first,
                "navigation": (navigation or {}).get("evidence") or {},
                "screenshot_path": screenshot_path,
                "capture_scale": float(capture_evidence.get("scale") or 1.0),
                "confidence": float(location.get("confidence") or 0.0),
                "reason": str(location.get("reason") or ""),
                "matched_text": str(location.get("matched_text") or ""),
                "element_role": str(location.get("element_role") or ""),
                "alternatives": list(location.get("alternatives") or []),
                "semantic_target": dict(preview.get("semantic_target") or {}),
                "locate_attempts": locate_attempts,
                "window_title": str((selected_window or {}).get("window_title") or window_title),
                "process_id": expected_process_id,
                "window_handle": expected_window_handle,
                "window_count": len(windows),
                "post_action": post_action,
            },
            "failure_category": type_result.get("failure_category"),
        }

    def _browser_windows(self, *, timeout_seconds: int) -> list[dict[str, Any]]:
        result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="list_windows",
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        evidence = dict(result.get("evidence") or {})
        items = [dict(item) for item in (evidence.get("items") or []) if isinstance(item, dict)]
        return [item for item in items if self._is_browser_process_name(str(item.get("process_name") or ""))]

    def _pick_browser_window(self, windows: list[dict[str, Any]], *, hint: str) -> dict[str, Any] | None:
        if not windows:
            return None
        lowered_hint = str(hint or "").strip().lower()
        if lowered_hint:
            for item in windows:
                if lowered_hint in str(item.get("window_title") or "").lower():
                    return item
        return windows[0]

    def _activate_window(self, window_title: str, *, timeout_seconds: int) -> bool:
        if not window_title:
            return False
        try:
            self.gui_adapter.execute(
                ToolActionRequest(
                    adapter_name="gui",
                    action="activate_window",
                    target=window_title,
                    policy_approved=True,
                    timeout_seconds=timeout_seconds,
                )
            )
            return True
        except Exception:
            return False

    def _prepare_browser_context(
        self,
        *,
        navigation_target: str,
        window_title_hint: str,
        timeout_seconds: int,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any] | None]:
        windows = self._browser_windows(timeout_seconds=timeout_seconds)
        hint = window_title_hint or self._default_window_hint(navigation_target)
        selected_window = self._pick_browser_window(windows, hint=hint)
        navigation: dict[str, Any] | None = None
        if navigation_target:
            if selected_window is not None:
                active_window_title = str(selected_window.get("window_title") or "").strip()
                if active_window_title:
                    activated = self._activate_window(active_window_title, timeout_seconds=timeout_seconds)
                    if activated:
                        time.sleep(0.3)
                    try:
                        navigation = self.gui_adapter.execute(
                            ToolActionRequest(
                                adapter_name="gui",
                                action="send_keys",
                                target=active_window_title,
                                parameters={
                                    "keys": f"^l{navigation_target}{{ENTER}}",
                                    "pause_ms": 350,
                                    "allow_active_window_fallback": True,
                                },
                                policy_approved=True,
                                timeout_seconds=timeout_seconds,
                            )
                        )
                    except Exception:
                        navigation = None
            if navigation is None:
                navigation = self.browser_adapter.execute(
                    ToolActionRequest(
                        adapter_name="web_browser",
                        action="open_url",
                        target=navigation_target,
                        policy_approved=True,
                        timeout_seconds=timeout_seconds,
                    )
                )
            time.sleep(2.0)
        windows = self._browser_windows(timeout_seconds=timeout_seconds)
        selected_window = self._pick_browser_window(windows, hint=hint)
        if selected_window is not None:
            self._activate_window(str(selected_window.get("window_title") or ""), timeout_seconds=timeout_seconds)
            time.sleep(0.3)
        return navigation, windows, selected_window

    def _locate_browser_target(
        self,
        *,
        target_label: str,
        navigation_target: str,
        window_title_hint: str,
        locate_context: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        navigation, windows, selected_window = self._prepare_browser_context(
            navigation_target=navigation_target,
            window_title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        capture = self._capture_browser_screenshot(timeout_seconds=timeout_seconds)
        screenshot_path = str((((capture.get("evidence") or {}).get("screenshot_path")) or "")).strip()
        location = self.inspector.locate_click_target(
            image_path=Path(screenshot_path),
            target_label=target_label,
            context=locate_context.format(
                window_hint=str((selected_window or {}).get("window_title") or window_title_hint or "n/a")
            ),
        )
        if bool(location.get("supported")) and bool(location.get("found")):
            return {
                "navigation": navigation,
                "windows": windows,
                "selected_window": selected_window,
                "capture": capture,
                "screenshot_path": screenshot_path,
                "location": location,
                "locate_attempts": 1,
            }
        time.sleep(0.4)
        _, retry_windows, retry_selected_window = self._prepare_browser_context(
            navigation_target="",
            window_title_hint=str((selected_window or {}).get("window_title") or window_title_hint).strip(),
            timeout_seconds=timeout_seconds,
        )
        retry_capture = self._capture_browser_screenshot(timeout_seconds=timeout_seconds)
        retry_screenshot_path = str((((retry_capture.get("evidence") or {}).get("screenshot_path")) or "")).strip()
        retry_location = self.inspector.locate_click_target(
            image_path=Path(retry_screenshot_path),
            target_label=target_label,
            context=locate_context.format(
                window_hint=str((retry_selected_window or {}).get("window_title") or window_title_hint or "n/a")
            ),
        )
        return {
            "navigation": navigation,
            "windows": retry_windows or windows,
            "selected_window": retry_selected_window or selected_window,
            "capture": retry_capture,
            "screenshot_path": retry_screenshot_path,
            "location": retry_location,
            "locate_attempts": 2,
        }

    def _target_locate_context(self, *, base_context: str, semantic_target: dict[str, Any]) -> str:
        parts = [base_context]
        target_role = str(semantic_target.get("target_role") or "").strip()
        nearby_text = str(semantic_target.get("nearby_text") or "").strip()
        ordinal = str(semantic_target.get("ordinal") or "").strip()
        disambiguation = str(semantic_target.get("disambiguation") or "").strip()
        expected_text = str(semantic_target.get("expected_text") or "").strip()
        if target_role:
            parts.append(f"Expected element role: {target_role}.")
        if nearby_text:
            parts.append(f"Prefer the target nearest this visible text: {nearby_text}.")
        if ordinal:
            parts.append(f"Ordinal hint among similar matches: {ordinal}.")
        if expected_text:
            parts.append(f"Expected exact/nearby text: {expected_text}.")
        if disambiguation:
            parts.append(f"Disambiguation rule: {disambiguation}.")
        if len(parts) > 1:
            parts.append("If multiple visible targets still match, mark the result as ambiguous instead of guessing.")
        return " ".join(parts)

    def _ambiguous_target_block(
        self,
        *,
        label: str,
        navigation: dict[str, Any] | None,
        screenshot_path: str,
        location: dict[str, Any],
        locate_attempts: int,
        semantic_target: dict[str, Any],
    ) -> dict[str, Any] | None:
        confidence = float(location.get("confidence") or 0.0)
        if not bool(location.get("ambiguous")) or confidence >= 0.75:
            return None
        return {
            "status": "blocked",
            "detail": f"Refused to act on `{label}` because multiple visible targets still match.",
            "evidence": _with_desktop_safety_event(
                {
                    "label": label,
                    "navigation": (navigation or {}).get("evidence") or {},
                    "screenshot_path": screenshot_path,
                    "confidence": confidence,
                    "reason": str(location.get("reason") or ""),
                    "matched_text": str(location.get("matched_text") or ""),
                    "element_role": str(location.get("element_role") or ""),
                    "alternatives": list(location.get("alternatives") or []),
                    "semantic_target": semantic_target,
                    "locate_attempts": locate_attempts,
                },
                safety_event="ambiguous_target",
            ),
            "failure_category": "verification_failed",
        }

    def _capture_browser_screenshot(self, *, timeout_seconds: int) -> dict[str, Any]:
        return self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="capture_screen",
                parameters={"max_width": 1440, "max_height": 900},
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )

    def _observe_post_action(
        self,
        *,
        before_screenshot_path: Path,
        goal: str,
        context: str,
        default_page_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        time.sleep(0.5)
        capture = self._capture_browser_screenshot(timeout_seconds=timeout_seconds)
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "observed": False,
                "ui_changed": False,
                "detail": str(capture.get("detail") or "Post-action capture failed."),
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = Path(str((((capture.get("evidence") or {}).get("screenshot_path")) or "")).strip())
        changed = self._screenshot_signature(before_screenshot_path) != self._screenshot_signature(screenshot_path)
        inspection = self.inspector.describe_screen(
            image_path=screenshot_path,
            goal=goal,
            context=context,
        )
        if not bool(inspection.get("supported")):
            ocr_result = self._ocr_screenshot(screenshot_path, timeout_seconds=timeout_seconds)
            ocr_text = str(ocr_result.get("text") or "").strip()
            return {
                "observed": bool(changed or ocr_text),
                "ui_changed": bool(changed),
                "screenshot_path": str(screenshot_path),
                "summary": "",
                "visible_text": ocr_text,
                "page_hint": default_page_hint,
                "confidence": float(ocr_result.get("confidence") or 0.0),
                "model": str(ocr_result.get("engine") or inspection.get("model") or "windows_ocr"),
                "detail": str(inspection.get("detail") or ocr_result.get("detail") or ""),
            }
        summary = str(inspection.get("summary") or "").strip()
        visible_text = str(inspection.get("visible_text") or "").strip()
        return {
            "observed": bool(changed or summary or visible_text),
            "ui_changed": bool(changed),
            "screenshot_path": str(screenshot_path),
            "summary": summary,
            "visible_text": visible_text,
            "page_hint": str(inspection.get("page_hint") or default_page_hint),
            "confidence": float(inspection.get("confidence") or 0.0),
            "model": str(inspection.get("model") or ""),
            "detail": "",
        }

    def _screen_point_from_location(
        self,
        location: dict[str, Any],
        capture_evidence: dict[str, Any],
    ) -> tuple[int, int]:
        scale = float(capture_evidence.get("scale") or 1.0)
        click_x = int(location.get("x") or 0)
        click_y = int(location.get("y") or 0)
        if scale > 0 and scale < 1.0:
            click_x = int(round(click_x / scale))
            click_y = int(round(click_y / scale))
        return click_x, click_y

    def _screenshot_signature(self, image_path: Path) -> str:
        try:
            return hashlib.sha256(image_path.read_bytes()).hexdigest()
        except OSError:
            return ""

    def _default_window_hint(self, target: str) -> str:
        parsed = urllib.parse.urlparse(target)
        host = str(parsed.netloc or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]
        return host

    def _is_browser_process_name(self, process_name: str) -> bool:
        normalized = str(process_name or "").strip().lower()
        return normalized in WINDOWED_BROWSER_EXECUTABLES or normalized == "iexplore"

    def _ocr_screenshot(self, image_path: Path, *, timeout_seconds: int) -> dict[str, Any]:
        result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="ocr_image",
                parameters={"image_path": str(image_path)},
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        if str(result.get("status") or "").strip() != "completed":
            return {
                "supported": False,
                "detail": str(result.get("detail") or "GUI OCR failed."),
                "engine": "windows_ocr",
            }
        evidence = dict(result.get("evidence") or {})
        text = str(evidence.get("text") or "").strip()
        return {
            "supported": bool(text),
            "text": text[:12000],
            "line_count": int(evidence.get("line_count") or 0),
            "engine": str(evidence.get("engine") or "windows_ocr"),
            "confidence": 0.6,
        }


class GuiToolAdapter(ToolAdapterRuntime):
    def __init__(
        self,
        *,
        outputs_dir: Path,
        state_dir: Path | None = None,
        prefer_broker: bool = True,
        broker_client: GuiBrokerClient | None = None,
    ) -> None:
        self.outputs_dir = outputs_dir
        self.state_dir = state_dir or get_settings().state_dir
        self.prefer_broker = prefer_broker
        self._launched_processes: dict[int, subprocess.Popen[Any]] = {}
        self.broker_client = broker_client or GuiBrokerClient(state_dir=self.state_dir)

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in GUI_ACTIONS:
            raise ValueError(f"Unsupported gui action: {action}")
        preview: dict[str, Any] = {
            "adapter_name": "gui",
            "action": action,
            "target": request.target,
            "parameters": dict(request.parameters or {}),
        }
        if action == "open_path":
            path = self._resolve_open_path(request)
            preview["path"] = str(path)
            preview["exists"] = path.exists()
            preview["path_kind"] = "directory" if path.exists() and path.is_dir() else "file"
        if action == "capture_screen":
            preview["output_path"] = str(self._capture_output_path(request.parameters))
        if action == "ocr_image":
            preview["image_path"] = str(self._resolve_image_path(request))
        if action == "terminate_process":
            preview["pid"] = self._resolve_pid(request)
        if action == "click_point":
            x, y = self._resolve_click_point(request)
            preview["x"] = x
            preview["y"] = y
        if action == "send_keys":
            window_title = str(request.target or request.parameters.get("window_title") or "").strip()
            preview["window_title"] = window_title
            if window_title and (
                (not request.policy_approved and not request.confirmed)
                or (request.confirmed and bool(request.confirmation_token))
            ):
                matched = self._enumerate_windows(timeout_seconds=min(5, max(1, int(request.timeout_seconds or 5))))
                lowered = window_title.lower()
                selected_window = next((item for item in matched if lowered in str(item.get("window_title") or "").lower()), None)
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
        return preview

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = getattr(request, "_preview", None)
        if not isinstance(preview, dict):
            preview = self.preview(request)
        action = preview["action"]
        timeout_seconds = max(1, int(request.timeout_seconds or 30))
        if self.prefer_broker and self.broker_client.is_available():
            return self._execute_via_broker(request, preview=preview, timeout_seconds=timeout_seconds)
        if action == "open_path":
            return self._open_path(request, timeout_seconds=timeout_seconds)
        if action == "launch_process":
            return self._launch_process(request, timeout_seconds=timeout_seconds)
        if action == "list_windows":
            return self._list_windows(request, timeout_seconds=timeout_seconds)
        if action == "capture_screen":
            return self._capture_screen(request, timeout_seconds=timeout_seconds)
        if action == "send_keys":
            return self._send_keys(request, timeout_seconds=timeout_seconds)
        if action == "activate_window":
            return self._activate_window(request, timeout_seconds=timeout_seconds)
        if action == "click_point":
            return self._click_point(request, timeout_seconds=timeout_seconds)
        if action == "ocr_image":
            return self._ocr_image(request, timeout_seconds=timeout_seconds)
        if action == "terminate_process":
            return self._terminate_process(request, timeout_seconds=timeout_seconds)
        raise ValueError(f"Unsupported gui action: {action}")

    def broker_snapshot(self) -> dict[str, Any]:
        return self.broker_client.snapshot()

    def _execute_via_broker(
        self,
        request: ToolActionRequest,
        *,
        preview: dict[str, Any],
        timeout_seconds: int,
    ) -> dict[str, Any]:
        payload = {
            "action": str(preview["action"]),
            "target": request.target,
            "parameters": dict(request.parameters or {}),
            "timeout_seconds": timeout_seconds,
        }
        if preview["action"] == "open_path":
            payload["parameters"]["path"] = preview["path"]
        if preview["action"] == "capture_screen":
            payload["parameters"]["output_path"] = preview["output_path"]
        if preview["action"] == "ocr_image":
            payload["parameters"]["image_path"] = preview["image_path"]
        if preview["action"] == "terminate_process":
            payload["parameters"]["pid"] = preview["pid"]
        if preview["action"] == "click_point":
            payload["parameters"]["x"] = preview["x"]
            payload["parameters"]["y"] = preview["y"]
        response = self.broker_client.submit(payload, timeout_seconds=timeout_seconds + 10)
        return {
            "status": str(response.get("status") or "failed"),
            "detail": str(response.get("detail") or "GUI broker returned no detail."),
            "evidence": dict(response.get("evidence") or {}),
            "failure_category": response.get("failure_category"),
        }

    def _open_path(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        del timeout_seconds
        path = self._resolve_open_path(request)
        if not path.exists():
            return {
                "status": "blocked",
                "detail": f"Path does not exist: {path}",
                "evidence": {"path": str(path)},
                "failure_category": "verification_failed",
            }
        if os.name == "nt" and hasattr(os, "startfile"):
            os.startfile(str(path))  # type: ignore[attr-defined]
            return {
                "status": "completed",
                "detail": "GUI path open request issued.",
                "evidence": {
                    "path": str(path),
                    "path_kind": "directory" if path.is_dir() else "file",
                    "launcher": "windows_shell",
                    "opened": True,
                },
            }
        command = ["xdg-open", str(path)]
        process = subprocess.Popen(command, cwd=str(path.parent if path.is_file() else path))
        return {
            "status": "completed",
            "detail": "GUI path open request issued.",
            "evidence": {
                "path": str(path),
                "path_kind": "directory" if path.is_dir() else "file",
                "launcher": "subprocess",
                "opened": True,
                "pid": process.pid,
                "command": command,
            },
        }

    def _launch_process(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        command = str(request.target or request.parameters.get("command") or "").strip()
        if not command:
            raise ValueError("GUI launch_process requires a command target")
        args = [str(item) for item in (request.parameters.get("args") or [])]
        process = subprocess.Popen([command, *args], cwd=str(get_settings().root_dir))
        self._launched_processes[process.pid] = process
        evidence = {"pid": process.pid, "command": [command, *args]}
        if self._should_expect_visible_window(command, request.parameters):
            matched_windows = self._wait_for_visible_window(
                process_names=self._expected_window_process_names(command, request.parameters),
                timeout_seconds=min(timeout_seconds, 6),
            )
            evidence["window_count"] = len(matched_windows)
            if matched_windows:
                evidence["items"] = matched_windows[:5]
            else:
                return {
                    "status": "blocked",
                    "detail": (
                        "GUI process launch request completed but no visible window appeared. "
                        "The GUI broker is likely not attached to the active desktop session."
                    ),
                    "evidence": _with_desktop_safety_event(
                        evidence,
                        safety_event="desktop_session_detached",
                    ),
                    "failure_category": "verification_failed",
                }
        return {
            "status": "completed",
            "detail": "GUI process launched.",
            "evidence": evidence,
        }

    def _list_windows(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        filter_title = str(request.target or request.parameters.get("window_title_contains") or "").strip()
        normalized_items = self._enumerate_windows(timeout_seconds=timeout_seconds)
        if filter_title:
            lowered = filter_title.lower()
            normalized_items = [
                item for item in normalized_items if lowered in item["window_title"].lower()
            ]
            if not normalized_items:
                app_activate_result = self._try_app_activate(filter_title, timeout_seconds=timeout_seconds)
                if app_activate_result:
                    normalized_items = [
                        {
                            "id": 0,
                            "process_id": 0,
                            "window_handle": "",
                            "process_name": "unknown",
                            "window_title": filter_title,
                            "discovery_mode": "app_activate",
                        }
                    ]
        return {
            "status": "completed",
            "detail": "GUI window enumeration completed.",
            "evidence": {"window_count": len(normalized_items), "items": normalized_items},
        }

    def _enumerate_windows(self, *, timeout_seconds: int) -> list[dict[str, Any]]:
        script = """
if (-not ("WindowEnumerator" -as [type])) {
    Add-Type @"
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

public class WindowInfo {
    public int Id { get; set; }
    public int ProcessId { get; set; }
    public string WindowHandle { get; set; }
    public string ProcessName { get; set; }
    public string MainWindowTitle { get; set; }
}

public static class WindowEnumerator {
    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    private static extern int GetWindowTextLength(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    public static List<WindowInfo> GetWindows() {
        List<WindowInfo> items = new List<WindowInfo>();
        EnumWindows(delegate (IntPtr hWnd, IntPtr lParam) {
            if (!IsWindowVisible(hWnd)) {
                return true;
            }

            int length = GetWindowTextLength(hWnd);
            if (length <= 0) {
                return true;
            }

            StringBuilder builder = new StringBuilder(length + 1);
            GetWindowText(hWnd, builder, builder.Capacity);
            string title = builder.ToString();
            if (string.IsNullOrWhiteSpace(title)) {
                return true;
            }

            int pid;
            GetWindowThreadProcessId(hWnd, out pid);
            string processName = "";
            try {
                processName = Process.GetProcessById(pid).ProcessName;
            } catch {
                processName = "";
            }

            items.Add(new WindowInfo {
                Id = pid,
                ProcessId = pid,
                WindowHandle = hWnd.ToInt64().ToString("X"),
                ProcessName = processName,
                MainWindowTitle = title
            });
            return true;
        }, IntPtr.Zero);
        return items;
    }
}
"@
}
$items = [WindowEnumerator]::GetWindows()
$items | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        items = payload if isinstance(payload, list) else ([payload] if payload else [])
        return [
            {
                "id": int(item.get("Id") or 0),
                "process_id": int(item.get("ProcessId") or item.get("Id") or 0),
                "window_handle": str(item.get("WindowHandle") or "").strip(),
                "process_name": str(item.get("ProcessName") or ""),
                "window_title": str(item.get("MainWindowTitle") or ""),
            }
            for item in items
            if isinstance(item, dict)
        ]

    def _should_expect_visible_window(self, command: str, parameters: dict[str, Any]) -> bool:
        if bool(parameters.get("expect_window")):
            return True
        return Path(command).stem.lower() in WINDOWED_BROWSER_EXECUTABLES

    def _expected_window_process_names(self, command: str, parameters: dict[str, Any]) -> set[str]:
        explicit_names = {
            str(item).strip().lower()
            for item in (parameters.get("window_process_names") or [])
            if str(item).strip()
        }
        if explicit_names:
            return explicit_names
        stem = Path(command).stem.lower()
        return {stem} if stem else set()

    def _wait_for_visible_window(self, *, process_names: set[str], timeout_seconds: int) -> list[dict[str, Any]]:
        deadline = time.monotonic() + max(1, timeout_seconds)
        while time.monotonic() < deadline:
            items = self._enumerate_windows(timeout_seconds=min(2, max(1, timeout_seconds)))
            matched = [
                item
                for item in items
                if not process_names or item["process_name"].lower() in process_names
            ]
            if matched:
                return matched
            time.sleep(0.4)
        return []

    def _capture_screen(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        output_path = self._capture_output_path(request.parameters)
        escaped_path = self._ps_single_quote(str(output_path))
        max_width = max(0, int(request.parameters.get("max_width") or 0))
        max_height = max(0, int(request.parameters.get("max_height") or 0))
        script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($bounds.Left, $bounds.Top, 0, 0, $bitmap.Size)
$targetBitmap = $bitmap
$savedWidth = $bounds.Width
$savedHeight = $bounds.Height
$scale = 1.0
$maxWidth = {max_width}
$maxHeight = {max_height}
if (($maxWidth -gt 0 -or $maxHeight -gt 0) -and ($bounds.Width -gt 0) -and ($bounds.Height -gt 0)) {{
    $widthScale = if ($maxWidth -gt 0) {{ [double]$maxWidth / [double]$bounds.Width }} else {{ 1.0 }}
    $heightScale = if ($maxHeight -gt 0) {{ [double]$maxHeight / [double]$bounds.Height }} else {{ 1.0 }}
    $scale = [Math]::Min($widthScale, $heightScale)
    if ($scale -lt 1.0) {{
        $savedWidth = [Math]::Max(1, [int][Math]::Round($bounds.Width * $scale))
        $savedHeight = [Math]::Max(1, [int][Math]::Round($bounds.Height * $scale))
        $resizedBitmap = New-Object System.Drawing.Bitmap $savedWidth, $savedHeight
        $resizeGraphics = [System.Drawing.Graphics]::FromImage($resizedBitmap)
        $resizeGraphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $resizeGraphics.DrawImage($bitmap, 0, 0, $savedWidth, $savedHeight)
        $resizeGraphics.Dispose()
        $targetBitmap = $resizedBitmap
    }} else {{
        $scale = 1.0
    }}
}}
$targetBitmap.Save('{escaped_path}', [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose()
$bitmap.Dispose()
if ($targetBitmap -ne $bitmap) {{
    $targetBitmap.Dispose()
}}
@{{
    path = '{escaped_path}'
    width = $bounds.Width
    height = $bounds.Height
    saved_width = $savedWidth
    saved_height = $savedHeight
    scale = $scale
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        return {
            "status": "completed",
            "detail": "GUI screen capture completed.",
            "evidence": {
                "screenshot_path": str(payload.get("path") or output_path),
                "width": int(payload.get("width") or 0),
                "height": int(payload.get("height") or 0),
                "saved_width": int(payload.get("saved_width") or payload.get("width") or 0),
                "saved_height": int(payload.get("saved_height") or payload.get("height") or 0),
                "scale": float(payload.get("scale") or 1.0),
            },
        }

    def _send_keys(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        window_title = str(request.target or request.parameters.get("window_title") or "").strip()
        keys = str(request.parameters.get("keys") or "").strip()
        allow_active_window_fallback = bool(request.parameters.get("allow_active_window_fallback"))
        require_target_match = bool(request.parameters.get("require_target_match", bool(window_title)))
        expected_process_id = int(request.parameters.get("expected_process_id") or 0)
        expected_window_handle = str(request.parameters.get("expected_window_handle") or "").strip()
        if not window_title and not allow_active_window_fallback:
            raise ValueError("GUI send_keys requires a window_title target")
        if not keys:
            raise ValueError("GUI send_keys requires keys")
        pause_ms = max(100, int(request.parameters.get("pause_ms") or 250))
        escaped_title = self._ps_single_quote(window_title)
        escaped_keys = self._ps_single_quote(keys)
        script = f"""
if (-not ("WindowInspector" -as [type])) {{
    Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class WindowInspector {{
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern int GetWindowTextLength(IntPtr hWnd);

    public static string ForegroundWindowTitle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        int length = GetWindowTextLength(handle);
        StringBuilder builder = new StringBuilder(Math.Max(length + 1, 512));
        GetWindowText(handle, builder, builder.Capacity);
        return builder.ToString();
    }}

    public static string ForegroundWindowHandle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        return handle.ToInt64().ToString("X");
    }}

    public static int ForegroundProcessId() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return 0;
        }}
        int processId;
        GetWindowThreadProcessId(handle, out processId);
        return processId;
    }}
}}
"@
}}
$shell = New-Object -ComObject WScript.Shell
${"allowFallback"} = ${str(allow_active_window_fallback).lower()}
$requireTargetMatch = ${str(require_target_match).lower()}
$expectedProcessId = {expected_process_id}
$expectedWindowHandle = '{self._ps_single_quote(expected_window_handle)}'
$activated = $false
if ('{escaped_title}') {{
    $activated = $shell.AppActivate('{escaped_title}')
}}
if (-not $activated -and -not $allowFallback) {{
    throw 'Window not found'
}}
Start-Sleep -Milliseconds {pause_ms}
$activeWindowTitle = [WindowInspector]::ForegroundWindowTitle()
$activeWindowHandle = [WindowInspector]::ForegroundWindowHandle()
$activeProcessId = [WindowInspector]::ForegroundProcessId()
$targetMatched = $true
if ($requireTargetMatch -and '{escaped_title}') {{
    $targetMatched = $activeWindowTitle -like ('*' + '{escaped_title}' + '*')
}}
if ($targetMatched -and $expectedWindowHandle) {{
    $targetMatched = $activeWindowHandle -eq $expectedWindowHandle
}}
if ($targetMatched -and $expectedProcessId -gt 0) {{
    $targetMatched = $activeProcessId -eq $expectedProcessId
}}
if ($targetMatched) {{
    $shell.SendKeys('{escaped_keys}')
}}
@{{
    window_title = '{escaped_title}'
    keys = '{escaped_keys}'
    activated = $activated
    used_active_window_fallback = (-not $activated -and $allowFallback)
    active_window_title = $activeWindowTitle
    active_window_handle = $activeWindowHandle
    active_process_id = $activeProcessId
    expected_window_handle = $expectedWindowHandle
    expected_process_id = $expectedProcessId
    target_matched = $targetMatched
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        evidence = {
            "window_title": str(payload.get("window_title") or window_title),
            "keys": str(payload.get("keys") or keys),
            "activated": bool(payload.get("activated", False)),
            "used_active_window_fallback": bool(payload.get("used_active_window_fallback", False)),
            "active_window_title": str(payload.get("active_window_title") or "").strip(),
            "active_window_handle": str(payload.get("active_window_handle") or "").strip(),
            "active_process_id": int(payload.get("active_process_id") or 0),
            "expected_window_title": window_title,
            "expected_window_handle": str(payload.get("expected_window_handle") or expected_window_handle).strip(),
            "expected_process_id": int(payload.get("expected_process_id") or expected_process_id or 0),
            "target_matched": bool(payload.get("target_matched", not require_target_match)),
        }
        if require_target_match and not evidence["target_matched"]:
            retry_result = self._retry_send_keys_after_refocus(
                request=request,
                timeout_seconds=timeout_seconds,
            )
            if retry_result is not None:
                retry_evidence = dict((retry_result.get("evidence") or {}))
                retry_evidence["refocus_attempted"] = True
                retry_result["evidence"] = retry_evidence
                return retry_result
            evidence["refocus_attempted"] = False
            return {
                "status": "blocked",
                "detail": "Refused to send keys because the active window did not match the requested target.",
                "evidence": _with_desktop_safety_event(
                    evidence,
                    safety_event="foreground_window_mismatch",
                ),
                "failure_category": "verification_failed",
            }
        return {
            "status": "completed",
            "detail": "GUI key sequence sent.",
            "evidence": evidence,
        }

    def _activate_window(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        window_title = str(request.target or request.parameters.get("window_title") or "").strip()
        if not window_title:
            raise ValueError("GUI activate_window requires a window_title target")
        escaped_title = self._ps_single_quote(window_title)
        script = f"""
if (-not ("WindowInspector" -as [type])) {{
    Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class WindowInspector {{
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern int GetWindowTextLength(IntPtr hWnd);

    public static string ForegroundWindowTitle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        int length = GetWindowTextLength(handle);
        StringBuilder builder = new StringBuilder(Math.Max(length + 1, 512));
        GetWindowText(handle, builder, builder.Capacity);
        return builder.ToString();
    }}

    public static string ForegroundWindowHandle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        return handle.ToInt64().ToString("X");
    }}

    public static int ForegroundProcessId() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return 0;
        }}
        int processId;
        GetWindowThreadProcessId(handle, out processId);
        return processId;
    }}
}}
"@
}}
$shell = New-Object -ComObject WScript.Shell
if (-not $shell.AppActivate('{escaped_title}')) {{
    throw 'Window not found'
}}
Start-Sleep -Milliseconds 200
$activeWindowTitle = [WindowInspector]::ForegroundWindowTitle()
$activeWindowHandle = [WindowInspector]::ForegroundWindowHandle()
$activeProcessId = [WindowInspector]::ForegroundProcessId()
$targetMatched = $activeWindowTitle -like ('*' + '{escaped_title}' + '*')
@{{ window_title = '{escaped_title}'; activated = $true; active_window_title = $activeWindowTitle; active_window_handle = $activeWindowHandle; active_process_id = $activeProcessId; target_matched = $targetMatched }} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        evidence = {
            "window_title": str(payload.get("window_title") or window_title),
            "activated": bool(payload.get("activated", True)),
            "active_window_title": str(payload.get("active_window_title") or "").strip(),
            "active_window_handle": str(payload.get("active_window_handle") or "").strip(),
            "active_process_id": int(payload.get("active_process_id") or 0),
            "target_matched": bool(payload.get("target_matched", True)),
        }
        if not evidence["target_matched"]:
            return {
                "status": "blocked",
                "detail": "Refused to continue because the requested window was not foreground after activation.",
                "evidence": _with_desktop_safety_event(
                    evidence,
                    safety_event="foreground_window_mismatch",
                ),
                "failure_category": "verification_failed",
            }
        return {
            "status": "completed",
            "detail": "GUI window activated.",
            "evidence": evidence,
        }

    def _click_point(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        x, y = self._resolve_click_point(request)
        pause_ms = max(50, int(request.parameters.get("pause_ms") or 120))
        expected_window_title = str(request.parameters.get("expected_window_title") or "").strip()
        require_target_match = bool(request.parameters.get("require_target_match", bool(expected_window_title)))
        expected_process_id = int(request.parameters.get("expected_process_id") or 0)
        expected_window_handle = str(request.parameters.get("expected_window_handle") or "").strip()
        escaped_expected_title = self._ps_single_quote(expected_window_title)
        script = f"""
if (-not ("MouseOps" -as [type])) {{
    Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class MouseOps {{
    [DllImport("user32.dll")]
    public static extern bool SetCursorPos(int X, int Y);

    [DllImport("user32.dll")]
    public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern int GetWindowTextLength(IntPtr hWnd);

    public static string ForegroundWindowTitle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        int length = GetWindowTextLength(handle);
        StringBuilder builder = new StringBuilder(Math.Max(length + 1, 512));
        GetWindowText(handle, builder, builder.Capacity);
        return builder.ToString();
    }}

    public static string ForegroundWindowHandle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        return handle.ToInt64().ToString("X");
    }}

    public static int ForegroundProcessId() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return 0;
        }}
        int processId;
        GetWindowThreadProcessId(handle, out processId);
        return processId;
    }}
}}
"@
}}
[string]$expectedWindowTitle = '{escaped_expected_title}'
[string]$expectedWindowHandle = '{self._ps_single_quote(expected_window_handle)}'
[int]$expectedProcessId = {expected_process_id}
[bool]$requireTargetMatch = ${str(require_target_match).lower()}
$activeWindowTitle = [MouseOps]::ForegroundWindowTitle()
$activeWindowHandle = [MouseOps]::ForegroundWindowHandle()
$activeProcessId = [MouseOps]::ForegroundProcessId()
$targetMatched = $true
if ($requireTargetMatch -and $expectedWindowTitle) {{
    $targetMatched = $activeWindowTitle -like ('*' + $expectedWindowTitle + '*')
}}
if ($targetMatched -and $expectedWindowHandle) {{
    $targetMatched = $activeWindowHandle -eq $expectedWindowHandle
}}
if ($targetMatched -and $expectedProcessId -gt 0) {{
    $targetMatched = $activeProcessId -eq $expectedProcessId
}}
[bool]$clicked = $false
if ($targetMatched) {{
[MouseOps]::SetCursorPos({x}, {y}) | Out-Null
Start-Sleep -Milliseconds {pause_ms}
[MouseOps]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 60
[MouseOps]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
$clicked = $true
}}
@{{ x = {x}; y = {y}; clicked = $clicked; active_window_title = $activeWindowTitle; active_window_handle = $activeWindowHandle; active_process_id = $activeProcessId; expected_window_title = $expectedWindowTitle; expected_window_handle = $expectedWindowHandle; expected_process_id = $expectedProcessId; target_matched = $targetMatched }} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        evidence = {
            "x": int(payload.get("x") or x),
            "y": int(payload.get("y") or y),
            "clicked": bool(payload.get("clicked", True)),
            "active_window_title": str(payload.get("active_window_title") or "").strip(),
            "active_window_handle": str(payload.get("active_window_handle") or "").strip(),
            "active_process_id": int(payload.get("active_process_id") or 0),
            "expected_window_title": str(payload.get("expected_window_title") or expected_window_title),
            "expected_window_handle": str(payload.get("expected_window_handle") or expected_window_handle).strip(),
            "expected_process_id": int(payload.get("expected_process_id") or expected_process_id or 0),
            "target_matched": bool(payload.get("target_matched", not require_target_match)),
        }
        if require_target_match and not evidence["target_matched"]:
            retry_result = self._retry_click_point_after_refocus(
                request=request,
                timeout_seconds=timeout_seconds,
            )
            if retry_result is not None:
                retry_evidence = dict((retry_result.get("evidence") or {}))
                retry_evidence["refocus_attempted"] = True
                retry_result["evidence"] = retry_evidence
                return retry_result
            evidence["refocus_attempted"] = False
            return {
                "status": "blocked",
                "detail": "Refused to click because the active window did not match the requested target.",
                "evidence": _with_desktop_safety_event(
                    evidence,
                    safety_event="foreground_window_mismatch",
                ),
                "failure_category": "verification_failed",
            }
        return {
            "status": "completed",
            "detail": "GUI point click completed.",
            "evidence": evidence,
        }

    def _retry_send_keys_after_refocus(
        self,
        *,
        request: ToolActionRequest,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        parameters = dict(request.parameters or {})
        if bool(parameters.get("_refocus_retry")):
            return None
        window_title = str(request.target or parameters.get("window_title") or "").strip()
        refocus = self._refocus_window_for_retry(window_title=window_title, timeout_seconds=timeout_seconds)
        if refocus is None or str(refocus.get("status") or "").strip() != "completed":
            return None
        retry_parameters = dict(parameters)
        retry_parameters["_refocus_retry"] = True
        retry_request = ToolActionRequest(
            adapter_name=request.adapter_name,
            action=request.action,
            target=request.target,
            parameters=retry_parameters,
            dry_run=request.dry_run,
            confirmed=request.confirmed,
            policy_approved=request.policy_approved,
            confirmation_token=request.confirmation_token,
            timeout_seconds=request.timeout_seconds,
        )
        retry_result = self._send_keys(retry_request, timeout_seconds=timeout_seconds)
        retry_evidence = dict((retry_result.get("evidence") or {}))
        retry_evidence["refocus_result"] = {
            "status": str(refocus.get("status") or ""),
            "detail": str(refocus.get("detail") or ""),
            "target_matched": bool(((refocus.get("evidence") or {}).get("target_matched"))),
        }
        retry_result["evidence"] = retry_evidence
        if str(retry_result.get("status") or "").strip() == "completed":
            retry_result["detail"] = "GUI key sequence sent after refocusing the requested window."
        return retry_result

    def _retry_click_point_after_refocus(
        self,
        *,
        request: ToolActionRequest,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        parameters = dict(request.parameters or {})
        if bool(parameters.get("_refocus_retry")):
            return None
        expected_window_title = str(parameters.get("expected_window_title") or "").strip()
        refocus = self._refocus_window_for_retry(window_title=expected_window_title, timeout_seconds=timeout_seconds)
        if refocus is None or str(refocus.get("status") or "").strip() != "completed":
            return None
        retry_parameters = dict(parameters)
        retry_parameters["_refocus_retry"] = True
        retry_request = ToolActionRequest(
            adapter_name=request.adapter_name,
            action=request.action,
            target=request.target,
            parameters=retry_parameters,
            dry_run=request.dry_run,
            confirmed=request.confirmed,
            policy_approved=request.policy_approved,
            confirmation_token=request.confirmation_token,
            timeout_seconds=request.timeout_seconds,
        )
        retry_result = self._click_point(retry_request, timeout_seconds=timeout_seconds)
        retry_evidence = dict((retry_result.get("evidence") or {}))
        retry_evidence["refocus_result"] = {
            "status": str(refocus.get("status") or ""),
            "detail": str(refocus.get("detail") or ""),
            "target_matched": bool(((refocus.get("evidence") or {}).get("target_matched"))),
        }
        retry_result["evidence"] = retry_evidence
        if str(retry_result.get("status") or "").strip() == "completed":
            retry_result["detail"] = "GUI point click completed after refocusing the requested window."
        return retry_result

    def _refocus_window_for_retry(self, *, window_title: str, timeout_seconds: int) -> dict[str, Any] | None:
        if not str(window_title or "").strip():
            return None
        return self._activate_window(
            ToolActionRequest(
                adapter_name="gui",
                action="activate_window",
                target=window_title,
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            ),
            timeout_seconds=timeout_seconds,
        )

    def _ocr_image(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        image_path = self._resolve_image_path(request)
        escaped_path = self._ps_single_quote(str(image_path))
        script = f"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
function Invoke-WinRtAsync($operation, $resultType) {{
    $method = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1
    }})[0]
    $task = $method.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.Wait()
    return $task.Result
}}
$path = '{escaped_path}'
$file = Invoke-WinRtAsync ([Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime])
$stream = Invoke-WinRtAsync ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime])
$decoder = Invoke-WinRtAsync ([Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime])
$bitmap = Invoke-WinRtAsync ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime])
$engine = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {{
    throw 'Windows OCR engine is not available.'
}}
$ocr = Invoke-WinRtAsync ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType=WindowsRuntime])
$ocrText = [string]$ocr.Text
$lineCount = if ($null -ne $ocr.Lines) {{ @($ocr.Lines).Count }} else {{ 0 }}
@{{
    text = $ocrText
    line_count = $lineCount
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        return {
            "status": "completed",
            "detail": "GUI OCR completed.",
            "evidence": {
                "image_path": str(image_path),
                "text": str(payload.get("text") or ""),
                "line_count": int(payload.get("line_count") or 0),
                "engine": "windows_ocr",
            },
        }

    def _terminate_process(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        pid = self._resolve_pid(request)
        launched = self._launched_processes.get(pid)
        if launched is not None:
            if launched.poll() is None:
                launched.terminate()
                try:
                    launched.wait(timeout=timeout_seconds)
                except subprocess.TimeoutExpired:
                    launched.kill()
                    launched.wait(timeout=5)
            self._launched_processes.pop(pid, None)
            return {
                "status": "completed",
                "detail": "GUI process terminated.",
                "evidence": {
                    "pid": pid,
                    "terminated": True,
                    "return_code": launched.returncode,
                },
            }

        script = f"""
$process = Get-Process -Id {pid} -ErrorAction SilentlyContinue
if ($null -eq $process) {{
    throw 'Process not found'
}}
Stop-Process -Id {pid} -Force
@{{
    pid = {pid}
    terminated = $true
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        return {
            "status": "completed",
            "detail": "GUI process terminated.",
            "evidence": {
                "pid": int(payload.get("pid") or pid),
                "terminated": bool(payload.get("terminated", True)),
            },
        }

    def _capture_output_path(self, parameters: dict[str, Any] | None) -> Path:
        requested = str((parameters or {}).get("output_path") or "").strip()
        if requested:
            candidate = Path(requested)
            if not candidate.is_absolute():
                candidate = self.outputs_dir / candidate
        else:
            candidate = self.outputs_dir / f"gui_capture_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.png"
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return candidate.resolve()

    def _resolve_pid(self, request: ToolActionRequest) -> int:
        raw_value = request.parameters.get("pid") if request.parameters else None
        if raw_value is None:
            raw_value = request.target
        try:
            pid = int(str(raw_value or "").strip())
        except ValueError as exc:
            raise ValueError("GUI terminate_process requires a numeric pid target") from exc
        if pid <= 0:
            raise ValueError("GUI terminate_process requires a numeric pid target")
        return pid

    def _resolve_click_point(self, request: ToolActionRequest) -> tuple[int, int]:
        x_raw = request.parameters.get("x") if request.parameters else None
        y_raw = request.parameters.get("y") if request.parameters else None
        if x_raw is None and y_raw is None and request.target:
            raw_target = str(request.target).strip()
            if "," in raw_target:
                x_part, y_part = raw_target.split(",", 1)
                x_raw = x_part
                y_raw = y_part
        try:
            x = int(str(x_raw or "").strip())
            y = int(str(y_raw or "").strip())
        except ValueError as exc:
            raise ValueError("GUI click_point requires numeric x and y parameters") from exc
        if x < 0 or y < 0:
            raise ValueError("GUI click_point requires non-negative x and y parameters")
        return x, y

    def _resolve_image_path(self, request: ToolActionRequest) -> Path:
        raw_path = str(request.parameters.get("image_path") or request.target or "").strip()
        if not raw_path:
            raise ValueError("GUI ocr_image requires an image_path target")
        image_path = Path(raw_path)
        if not image_path.is_absolute():
            image_path = (self.outputs_dir / image_path).resolve()
        if not image_path.exists():
            raise ValueError(f"GUI OCR image does not exist: {image_path}")
        return image_path

    def _resolve_open_path(self, request: ToolActionRequest) -> Path:
        raw_path = str(request.target or request.parameters.get("path") or "").strip()
        if not raw_path:
            raise ValueError("GUI open_path requires a path target")
        return Path(raw_path).expanduser()

    def _run_powershell_json(self, script: str, *, timeout_seconds: int) -> Any:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout_seconds,
            check=False,
        )
        stdout_text = str(completed.stdout or "").strip()
        stderr_text = str(completed.stderr or "").strip()
        if completed.returncode != 0:
            stderr = stderr_text or stdout_text or "unknown powershell failure"
            raise RuntimeError(stderr)
        raw = stdout_text
        if not raw:
            return {}
        return json.loads(raw)

    def _ps_single_quote(self, value: str) -> str:
        return str(value).replace("'", "''")

    def _try_app_activate(self, window_title: str, *, timeout_seconds: int) -> bool:
        escaped_title = self._ps_single_quote(window_title)
        script = f"""
$shell = New-Object -ComObject WScript.Shell
@{{ matched = [bool]$shell.AppActivate('{escaped_title}') }} | ConvertTo-Json -Depth 4
""".strip()
        try:
            payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        except Exception:
            return False
        return bool(payload.get("matched"))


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

        try:
            output = adapter.execute(active_request)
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
        payload["task_result"] = result.to_task_result(contract=contract, path=str(self.latest_path)).as_dict()
        self.latest_path.parent.mkdir(parents=True, exist_ok=True)
        self.latest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        self._write_desktop_safety_audit(payload, request=request)
        payload["path"] = str(self.latest_path)
        return payload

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

    def _request_id(self) -> str:
        return f"tool-{uuid4().hex[:12]}"

    def _now(self) -> str:
        return datetime.now(timezone.utc).isoformat()
