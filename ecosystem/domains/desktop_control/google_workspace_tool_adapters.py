"""Google Drive & Gmail tool adapters — G5 split from ``software_tools``."""

from __future__ import annotations

from typing import Any

from ecosystem.config import get_settings
from ecosystem.domains.connectors import GoogleWorkspaceConnectorManager

from .software_tool_constants import GMAIL_ACTIONS, GOOGLE_DRIVE_ACTIONS
from .software_tool_models import ToolActionRequest, ToolAdapterRuntime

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
        if action == "create_text_file":
            preview["file_name"] = str(request.target or parameters.get("file_name") or parameters.get("name") or "").strip()
            preview["content"] = str(parameters.get("content") or "").strip()
            preview["parent_id"] = str(parameters.get("parent_id") or "").strip()
            preview["mime_type"] = str(parameters.get("mime_type") or "text/markdown").strip() or "text/markdown"
            if not preview["file_name"]:
                raise ValueError("google_drive create_text_file requires a file_name target")
            if not preview["content"]:
                raise ValueError("google_drive create_text_file requires content")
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
        if action == "create_text_file":
            payload = self.connector_manager.drive_create_text_file(
                name=str(preview.get("file_name") or ""),
                content=str(preview.get("content") or ""),
                parent_id=str(preview.get("parent_id") or ""),
                mime_type=str(preview.get("mime_type") or "text/markdown"),
                timeout_seconds=timeout_seconds,
            )
            return {
                "status": "completed",
                "detail": f"Google Drive create_text_file completed for `{payload.get('name') or preview.get('file_name')}`.",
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

