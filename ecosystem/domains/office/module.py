from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from ecosystem.config import get_settings
from ecosystem.observability.audit import write_action_audit_record
from ecosystem.observability.events import emit_event
from ecosystem.contracts import CapabilityDescriptor, HealthSnapshot, ModuleManifest
from ecosystem.domains.connectors import ConnectorsModule, GoogleWorkspaceConnectorManager
from ecosystem.domains.office.context import (
    build_context_pack,
    calendar_event_draft_artifact,
    calendar_event_artifact,
    document_draft_artifact,
    drive_file_artifact,
    email_draft_artifact,
    gmail_message_artifact,
    meeting_notes_artifact,
    normalize_context_scope,
    reminder_artifact,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class OfficeAssistantModule:
    def __init__(
        self,
        *,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
        connectors_module: ConnectorsModule | None = None,
        google_workspace_manager: GoogleWorkspaceConnectorManager | None = None,
        event_emitter=None,
    ) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.state_path = self.state_dir / "office_assistant_state.json"
        self.reminders_path = self.state_dir / "office_reminders.json"
        self.records_dir = self.outputs_dir / "office"
        self._connectors_module = connectors_module
        self._google_workspace_manager = google_workspace_manager
        self.event_emitter = event_emitter or emit_event

    @property
    def google_workspace(self) -> GoogleWorkspaceConnectorManager:
        if self._google_workspace_manager is not None:
            return self._google_workspace_manager
        if self._connectors_module is not None:
            return self._connectors_module.google_workspace
        self._google_workspace_manager = GoogleWorkspaceConnectorManager(state_dir=self.state_dir)
        return self._google_workspace_manager

    def snapshot(self) -> dict[str, Any]:
        connector_snapshot = self.google_workspace.snapshot()
        state = self._read_state()
        connector_statuses = self._connector_status_map(connector_snapshot)
        gmail_status = connector_statuses.get("gmail", "missing")
        drive_status = connector_statuses.get("google_drive", "missing")
        calendar_status = connector_statuses.get("google_calendar", "planned")
        ready_count = sum(1 for status in (gmail_status, drive_status, calendar_status) if status == "ready")
        if ready_count == 3:
            status = "ready"
        elif ready_count > 0:
            status = "partial"
        else:
            status = "missing"
        workflow_counts = dict(state.get("workflow_counts") or {})
        return {
            "updated_at": str(state.get("updated_at") or connector_snapshot.get("updated_at") or _utc_now()),
            "status": status,
            "available": status in {"ready", "partial"},
            "detail": (
                f"gmail={gmail_status}"
                f" | drive={drive_status}"
                f" | calendar={calendar_status}"
                f" | last_workflow={state.get('last_workflow') or 'none'}"
            ),
            "supported_workflows": [
                {
                    "name": "email_triage",
                    "status": "ready" if gmail_status == "ready" else "blocked",
                    "connectors": ["gmail"],
                },
                {
                    "name": "drive_summary",
                    "status": "ready" if drive_status == "ready" else "blocked",
                    "connectors": ["google_drive"],
                },
                {
                    "name": "email_stats_today",
                    "status": "ready" if gmail_status == "ready" else "blocked",
                    "connectors": ["gmail"],
                },
                {
                    "name": "daily_brief",
                    "status": "ready" if status in {"ready", "partial"} else "blocked",
                    "connectors": ["gmail", "google_drive", "google_calendar"],
                },
                {
                    "name": "send_test_email",
                    "status": "ready" if gmail_status == "ready" else "blocked",
                    "connectors": ["gmail"],
                },
                {
                    "name": "draft_reply",
                    "status": "ready" if gmail_status == "ready" else "blocked",
                    "connectors": ["gmail"],
                },
                {
                    "name": "send_email",
                    "status": "ready" if gmail_status == "ready" else "blocked",
                    "connectors": ["gmail"],
                },
                {
                    "name": "meeting_prep",
                    "status": "ready" if calendar_status == "ready" else "blocked",
                    "connectors": ["google_calendar", "gmail", "google_drive"],
                },
                {
                    "name": "calendar_agenda",
                    "status": "ready" if calendar_status == "ready" else "blocked",
                    "connectors": ["google_calendar"],
                },
                {
                    "name": "create_calendar_event",
                    "status": "ready" if calendar_status == "ready" else "blocked",
                    "connectors": ["google_calendar"],
                },
                {
                    "name": "create_reminder",
                    "status": "ready",
                    "connectors": [],
                },
                {
                    "name": "meeting_notes_summary",
                    "status": "ready",
                    "connectors": [],
                },
                {
                    "name": "compose_document",
                    "status": "ready",
                    "connectors": [],
                },
            ],
            "counters": {
                "workflow_count": int(sum(int(value or 0) for value in workflow_counts.values())),
                "email_triage_count": int(workflow_counts.get("email_triage") or 0),
                "drive_summary_count": int(workflow_counts.get("drive_summary") or 0),
                "email_stats_today_count": int(workflow_counts.get("email_stats_today") or 0),
                "calendar_agenda_count": int(workflow_counts.get("calendar_agenda") or 0),
                "create_calendar_event_count": int(workflow_counts.get("create_calendar_event") or 0),
                "create_reminder_count": int(workflow_counts.get("create_reminder") or 0),
                "meeting_notes_summary_count": int(workflow_counts.get("meeting_notes_summary") or 0),
                "compose_document_count": int(workflow_counts.get("compose_document") or 0),
                "meeting_prep_count": int(workflow_counts.get("meeting_prep") or 0),
                "daily_brief_count": int(workflow_counts.get("daily_brief") or 0),
                "send_test_email_count": int(workflow_counts.get("send_test_email") or 0),
                "draft_reply_count": int(workflow_counts.get("draft_reply") or 0),
                "send_email_count": int(workflow_counts.get("send_email") or 0),
                "failure_count": int(state.get("failure_count") or 0),
            },
            "last_activity": state,
            "google_workspace": connector_snapshot,
        }

    def email_triage(
        self,
        *,
        query: str = "",
        max_results: int = 8,
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("gmail")
        resolved_query = str(query or "").strip() or "in:inbox -category:promotions newer_than:7d"
        resolved_scope = normalize_context_scope(context_scope)
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="email_triage",
                connector_state=connector_state,
                detail=f"Gmail connector is not ready: {connector_state.detail}",
                extra={"query": resolved_query},
            )
        resolved_max_results = max(1, min(int(max_results or 8), 25))
        self._emit_progress(
            "OFFICE_EMAIL_TRIAGE",
            "Email triage started.",
            {"query": resolved_query, "max_results": resolved_max_results},
        )
        try:
            list_payload = self.google_workspace.gmail_list_messages(
                query=resolved_query,
                max_results=resolved_max_results,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            items: list[dict[str, Any]] = []
            failed_count = 0
            for item in list(list_payload.get("messages") or [])[:resolved_max_results]:
                message_id = str(dict(item).get("id") or "").strip()
                if not message_id:
                    continue
                try:
                    message_payload = self.google_workspace.gmail_get_message(
                        message_id,
                        format="metadata",
                        timeout_seconds=max(5, int(timeout_seconds or 20)),
                    )
                    items.append(self._normalize_gmail_message(message_payload))
                except Exception as exc:
                    failed_count += 1
                    items.append(
                        {
                            "id": message_id,
                            "thread_id": str(dict(item).get("threadId") or "").strip(),
                            "subject": "(message fetch failed)",
                            "from": "",
                            "to": "",
                            "date": "",
                            "internal_date": "",
                            "snippet": "",
                            "label_ids": [],
                            "category": "unknown",
                            "unread": False,
                            "important": False,
                            "starred": False,
                            "has_attachments": False,
                            "needs_attention": False,
                            "priority_score": 0,
                            "attention_reasons": [],
                            "web_url": self._gmail_web_url(message_id),
                            "status": "failed",
                            "detail": str(exc),
                        }
                    )
            items.sort(
                key=lambda entry: (
                    -int(entry.get("priority_score") or 0),
                    str(entry.get("internal_date") or ""),
                    str(entry.get("subject") or "").lower(),
                ),
                reverse=False,
            )
            attention_items = [item for item in items if item.get("needs_attention")]
            artifacts = [gmail_message_artifact(item, scope=resolved_scope) for item in items]
            result = {
                "status": "completed",
                "detail": (
                    f"Triaged {len(items)} Gmail messages"
                    f" | attention={len(attention_items)}"
                    f" | failed_fetches={failed_count}"
                ),
                "query": resolved_query,
                "message_count": len(items),
                "attention_count": len(attention_items),
                "failed_message_count": failed_count,
                "result_size_estimate": int(list_payload.get("result_size_estimate") or 0),
                "items": items,
                "highlights": [self._email_highlight(item) for item in attention_items[:3]],
                "artifacts": artifacts,
                "context_pack": build_context_pack(
                    workflow="email_triage",
                    status="completed",
                    summary=(
                        f"Email triage context for query {resolved_query}"
                        f" with {len(items)} messages and {len(attention_items)} needing attention."
                    ),
                    artifacts=artifacts,
                    scope=resolved_scope,
                    recommendations=["Review high-attention inbox threads first."] if attention_items else [],
                ),
            }
            return self._record_workflow_result("email_triage", result)
        except Exception as exc:
            return self._record_workflow_result(
                "email_triage",
                {
                    "status": "failed",
                    "detail": f"Gmail email triage failed: {exc}",
                    "query": resolved_query,
                    "message_count": 0,
                    "attention_count": 0,
                    "failed_message_count": 0,
                    "items": [],
                    "highlights": [],
                },
            )

    def email_stats_today(
        self,
        *,
        query: str = "",
        max_results: int = 25,
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("gmail")
        resolved_query = str(query or "").strip() or "newer_than:1d"
        resolved_scope = normalize_context_scope(context_scope)
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="email_stats_today",
                connector_state=connector_state,
                detail=f"Gmail connector is not ready: {connector_state.detail}",
                extra={"query": resolved_query},
            )
        resolved_max_results = max(1, min(int(max_results or 25), 50))
        self._emit_progress(
            "OFFICE_EMAIL_STATS",
            "Email stats for today started.",
            {"query": resolved_query, "max_results": resolved_max_results},
        )
        try:
            list_payload = self.google_workspace.gmail_list_messages(
                query=resolved_query,
                max_results=resolved_max_results,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            items: list[dict[str, Any]] = []
            for item in list(list_payload.get("messages") or [])[:resolved_max_results]:
                message_id = str(dict(item).get("id") or "").strip()
                if not message_id:
                    continue
                try:
                    payload = self.google_workspace.gmail_get_message(
                        message_id,
                        format="metadata",
                        timeout_seconds=max(5, int(timeout_seconds or 20)),
                    )
                except Exception:
                    continue
                items.append(self._normalize_gmail_message(payload))
            categories: dict[str, int] = {}
            sender_counts: dict[str, int] = {}
            unread_count = 0
            important_count = 0
            attention_count = 0
            attachment_count = 0
            for item in items:
                if bool(item.get("unread")):
                    unread_count += 1
                if bool(item.get("important")):
                    important_count += 1
                if bool(item.get("has_attachments")):
                    attachment_count += 1
                if int(item.get("priority_score") or 0) > 0:
                    attention_count += 1
                category = str(item.get("category") or "unknown").strip() or "unknown"
                categories[category] = int(categories.get(category) or 0) + 1
                sender = str(item.get("from") or "").strip()
                if sender:
                    sender_counts[sender] = int(sender_counts.get(sender) or 0) + 1
            top_senders = [
                {"sender": sender, "count": count}
                for sender, count in sorted(sender_counts.items(), key=lambda entry: (-entry[1], entry[0]))[:3]
            ]
            artifacts = [gmail_message_artifact(item, scope=resolved_scope) for item in items]
            result = {
                "status": "completed",
                "detail": (
                    f"Summarized today's email stats | messages={len(items)}"
                    f" | unread={unread_count} | attention={attention_count}"
                ),
                "query": resolved_query,
                "message_count": len(items),
                "stats": {
                    "unread_count": unread_count,
                    "important_count": important_count,
                    "attention_count": attention_count,
                    "attachment_count": attachment_count,
                },
                "categories": categories,
                "top_senders": top_senders,
                "items": items,
                "highlights": [self._email_highlight(item) for item in items[:3]],
                "artifacts": artifacts,
                "context_pack": build_context_pack(
                    workflow="email_stats_today",
                    status="completed",
                    summary=f"Email stats context for query {resolved_query} with {len(items)} message(s).",
                    artifacts=artifacts,
                    scope=resolved_scope,
                    recommendations=["Review high-attention or unread messages first."] if items else [],
                ),
            }
            return self._record_workflow_result("email_stats_today", result)
        except Exception as exc:
            return self._record_workflow_result(
                "email_stats_today",
                {
                    "status": "failed",
                    "detail": f"Gmail email_stats_today failed: {exc}",
                    "query": resolved_query,
                    "message_count": 0,
                    "stats": {
                        "unread_count": 0,
                        "important_count": 0,
                        "attention_count": 0,
                        "attachment_count": 0,
                    },
                    "categories": {},
                    "top_senders": [],
                    "items": [],
                    "highlights": [],
                },
            )

    def send_test_email(
        self,
        *,
        recipient: str = "",
        subject: str = "",
        body_text: str = "",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("gmail")
        resolved_recipient = str(recipient or "").strip() or self._default_test_email_recipient()
        resolved_subject = str(subject or "").strip() or self._default_test_email_subject()
        resolved_body_text = str(body_text or "").strip() or self._default_test_email_body(
            recipient=resolved_recipient,
        )
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="send_test_email",
                connector_state=connector_state,
                detail=f"Gmail connector is not ready: {connector_state.detail}",
                extra={
                    "recipient": resolved_recipient,
                    "subject": resolved_subject,
                },
            )
        if not resolved_recipient:
            return self._record_workflow_result(
                "send_test_email",
                {
                    "status": "failed",
                    "detail": "Test email recipient is not configured.",
                    "recipient": "",
                    "subject": resolved_subject,
                },
            )
        self._emit_progress(
            "OFFICE_SEND_TEST_EMAIL",
            "Office test email send started.",
            {
                "recipient": resolved_recipient,
                "subject": resolved_subject,
            },
        )
        try:
            send_payload = self.google_workspace.gmail_send_message(
                to=resolved_recipient,
                subject=resolved_subject,
                body_text=resolved_body_text,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            result = {
                "status": "completed",
                "detail": f"Sent Gmail test email to {resolved_recipient}.",
                "recipient": resolved_recipient,
                "subject": resolved_subject,
                "confirmed": True,
                "message_id": str(send_payload.get("id") or "").strip(),
                "thread_id": str(send_payload.get("thread_id") or "").strip(),
                "label_ids": list(send_payload.get("label_ids") or []),
                "body_preview": resolved_body_text[:200],
            }
            return self._record_workflow_result("send_test_email", result)
        except Exception as exc:
            return self._record_workflow_result(
                "send_test_email",
                {
                    "status": "failed",
                    "detail": f"Gmail test email send failed: {exc}",
                    "recipient": resolved_recipient,
                    "subject": resolved_subject,
                    "body_preview": resolved_body_text[:200],
                },
            )

    def draft_reply(
        self,
        *,
        message_id: str,
        instruction: str = "",
        tone: str = "professional",
        include_signature: bool = True,
        signature_text: str = "",
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("gmail")
        resolved_message_id = str(message_id or "").strip()
        resolved_instruction = str(instruction or "").strip()
        resolved_tone = str(tone or "").strip() or "professional"
        resolved_scope = normalize_context_scope(context_scope)
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="draft_reply",
                connector_state=connector_state,
                detail=f"Gmail connector is not ready: {connector_state.detail}",
                extra={"message_id": resolved_message_id},
            )
        if not resolved_message_id:
            return self._record_workflow_result(
                "draft_reply",
                {
                    "status": "failed",
                    "detail": "draft_reply requires a Gmail message_id target.",
                    "message_id": "",
                },
            )
        self._emit_progress(
            "OFFICE_DRAFT_REPLY",
            "Draft reply started.",
            {
                "message_id": resolved_message_id,
                "tone": resolved_tone,
            },
        )
        try:
            message_payload = self.google_workspace.gmail_get_message(
                resolved_message_id,
                format="metadata",
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            source_message = self._normalize_gmail_message(message_payload)
            recipient = self._reply_recipient(source_message)
            subject = self._reply_subject(source_message)
            body_text = self._build_reply_body(
                source_message=source_message,
                instruction=resolved_instruction,
                tone=resolved_tone,
                include_signature=bool(include_signature),
                signature_text=signature_text,
            )
            artifacts = [gmail_message_artifact(source_message, scope=resolved_scope)]
            result = {
                "status": "completed",
                "detail": f"Draft reply prepared for {recipient or 'unknown recipient'}.",
                "message_id": resolved_message_id,
                "source_message": source_message,
                "draft": {
                    "recipient": recipient,
                    "subject": subject,
                    "body_text": body_text,
                    "thread_id": str(source_message.get("thread_id") or "").strip(),
                    "tone": resolved_tone,
                    "instruction": resolved_instruction,
                },
                "send_preview": {
                    "confirmation_required": True,
                    "recipient": recipient,
                    "subject": subject,
                    "thread_id": str(source_message.get("thread_id") or "").strip(),
                },
                "artifacts": artifacts,
                "context_pack": build_context_pack(
                    workflow="draft_reply",
                    status="completed",
                    summary=f"Draft reply context for source message {resolved_message_id}.",
                    artifacts=artifacts,
                    scope=resolved_scope,
                    recommendations=["Review the draft, then confirm before sending."],
                ),
            }
            return self._record_workflow_result("draft_reply", result)
        except Exception as exc:
            return self._record_workflow_result(
                "draft_reply",
                {
                    "status": "failed",
                    "detail": f"Draft reply failed: {exc}",
                    "message_id": resolved_message_id,
                },
            )

    def send_email(
        self,
        *,
        recipient: str,
        subject: str,
        body_text: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        thread_id: str = "",
        confirmed: bool = False,
        context_scope: dict[str, Any] | None = None,
        evidence_artifacts: list[dict[str, Any]] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("gmail")
        resolved_recipient = str(recipient or "").strip()
        resolved_subject = str(subject or "").strip()
        resolved_body_text = str(body_text or "").strip()
        resolved_cc = [str(item).strip() for item in list(cc or []) if str(item).strip()]
        resolved_bcc = [str(item).strip() for item in list(bcc or []) if str(item).strip()]
        resolved_thread_id = str(thread_id or "").strip()
        resolved_scope = normalize_context_scope(context_scope)
        artifacts = [dict(item) for item in list(evidence_artifacts or []) if isinstance(item, dict)]
        artifacts.append(
            email_draft_artifact(
                recipient=resolved_recipient,
                subject=resolved_subject,
                body_text=resolved_body_text,
                thread_id=resolved_thread_id,
                scope=resolved_scope,
            )
        )
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="send_email",
                connector_state=connector_state,
                detail=f"Gmail connector is not ready: {connector_state.detail}",
                extra={
                    "recipient": resolved_recipient,
                    "subject": resolved_subject,
                },
            )
        if not resolved_recipient or not resolved_subject or not resolved_body_text:
            return self._record_workflow_result(
                "send_email",
                {
                    "status": "failed",
                    "detail": "send_email requires recipient, subject, and body_text.",
                    "recipient": resolved_recipient,
                    "subject": resolved_subject,
                },
            )
        if not bool(confirmed):
            return self._record_workflow_result(
                "send_email",
                {
                    "status": "needs_confirmation",
                    "detail": f"Email to {resolved_recipient} is ready but not confirmed.",
                    "recipient": resolved_recipient,
                    "subject": resolved_subject,
                    "cc": resolved_cc,
                    "bcc": resolved_bcc,
                    "thread_id": resolved_thread_id,
                    "body_preview": resolved_body_text[:500],
                    "confirmation_required": True,
                    "confirmed": False,
                    "artifacts": artifacts,
                    "context_pack": build_context_pack(
                        workflow="send_email",
                        status="needs_confirmation",
                        summary=f"Send preview for outbound email to {resolved_recipient}.",
                        artifacts=artifacts,
                        scope=resolved_scope,
                        recommendations=["Review the preview, then confirm before sending."],
                    ),
                },
            )
        self._emit_progress(
            "OFFICE_SEND_EMAIL",
            "Office email send started.",
            {
                "recipient": resolved_recipient,
                "subject": resolved_subject,
            },
        )
        try:
            send_payload = self.google_workspace.gmail_send_message(
                to=resolved_recipient,
                subject=resolved_subject,
                body_text=resolved_body_text,
                cc=resolved_cc,
                bcc=resolved_bcc,
                thread_id=resolved_thread_id,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            result = {
                "status": "completed",
                "detail": f"Sent Gmail email to {resolved_recipient}.",
                "recipient": resolved_recipient,
                "subject": resolved_subject,
                "cc": resolved_cc,
                "bcc": resolved_bcc,
                "thread_id": str(send_payload.get("thread_id") or resolved_thread_id).strip(),
                "message_id": str(send_payload.get("id") or "").strip(),
                "label_ids": list(send_payload.get("label_ids") or []),
                "body_preview": resolved_body_text[:500],
                "confirmation_required": False,
                "confirmed": True,
                "artifacts": artifacts,
                "context_pack": build_context_pack(
                    workflow="send_email",
                    status="completed",
                    summary=f"Sent outbound email to {resolved_recipient}.",
                    artifacts=artifacts,
                    scope=resolved_scope,
                ),
            }
            return self._record_workflow_result("send_email", result)
        except Exception as exc:
            return self._record_workflow_result(
                "send_email",
                {
                    "status": "failed",
                    "detail": f"Gmail send_email failed: {exc}",
                    "recipient": resolved_recipient,
                    "subject": resolved_subject,
                    "cc": resolved_cc,
                    "bcc": resolved_bcc,
                    "thread_id": resolved_thread_id,
                    "body_preview": resolved_body_text[:500],
                },
            )

    def drive_summary(
        self,
        *,
        query: str = "",
        page_size: int = 8,
        modified_within_days: int = 7,
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("google_drive")
        resolved_query = str(query or "").strip() or self._default_drive_query(modified_within_days)
        resolved_scope = normalize_context_scope(context_scope)
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="drive_summary",
                connector_state=connector_state,
                detail=f"Google Drive connector is not ready: {connector_state.detail}",
                extra={"query": resolved_query},
            )
        resolved_page_size = max(1, min(int(page_size or 8), 25))
        self._emit_progress(
            "OFFICE_DRIVE_SUMMARY",
            "Drive summary started.",
            {"query": resolved_query, "page_size": resolved_page_size},
        )
        try:
            drive_payload = self.google_workspace.drive_list_files(
                query=resolved_query,
                page_size=resolved_page_size,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            items = [self._normalize_drive_file(item) for item in list(drive_payload.get("files") or [])]
            categories: dict[str, int] = {}
            for item in items:
                category = str(item.get("category") or "other")
                categories[category] = int(categories.get(category) or 0) + 1
            artifacts = [drive_file_artifact(item, scope=resolved_scope) for item in items]
            result = {
                "status": "completed",
                "detail": f"Summarized {len(items)} Drive files | categories={len(categories)}",
                "query": resolved_query,
                "file_count": len(items),
                "categories": categories,
                "items": items,
                "highlights": [self._drive_highlight(item) for item in items[:3]],
                "next_page_token": drive_payload.get("next_page_token"),
                "artifacts": artifacts,
                "context_pack": build_context_pack(
                    workflow="drive_summary",
                    status="completed",
                    summary=f"Drive summary context for query {resolved_query} with {len(items)} file(s).",
                    artifacts=artifacts,
                    scope=resolved_scope,
                ),
            }
            return self._record_workflow_result("drive_summary", result)
        except Exception as exc:
            return self._record_workflow_result(
                "drive_summary",
                {
                    "status": "failed",
                    "detail": f"Google Drive summary failed: {exc}",
                    "query": resolved_query,
                    "file_count": 0,
                    "categories": {},
                    "items": [],
                    "highlights": [],
                    "next_page_token": None,
                },
            )

    def calendar_agenda(
        self,
        *,
        calendar_id: str = "primary",
        days_ahead: int = 1,
        max_results: int = 10,
        query: str = "",
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("google_calendar")
        resolved_scope = normalize_context_scope(context_scope)
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="calendar_agenda",
                connector_state=connector_state,
                detail=f"Google Calendar connector is not ready: {connector_state.detail}",
                extra={"calendar_id": str(calendar_id or "").strip() or "primary"},
            )
        window = self._default_calendar_window(days_ahead=days_ahead)
        resolved_calendar_id = str(calendar_id or "").strip() or "primary"
        resolved_max_results = max(1, min(int(max_results or 10), 25))
        self._emit_progress(
            "OFFICE_CALENDAR_AGENDA",
            "Calendar agenda started.",
            {
                "calendar_id": resolved_calendar_id,
                "days_ahead": max(1, int(days_ahead or 1)),
                "max_results": resolved_max_results,
            },
        )
        try:
            payload = self.google_workspace.calendar_list_events(
                calendar_id=resolved_calendar_id,
                time_min=window["time_min"],
                time_max=window["time_max"],
                max_results=resolved_max_results,
                query=str(query or "").strip(),
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            items = [self._normalize_calendar_event(item) for item in list(payload.get("events") or [])]
            timed_count = sum(1 for item in items if not item.get("all_day"))
            artifacts = [calendar_event_artifact(item, scope=resolved_scope) for item in items]
            result = {
                "status": "completed",
                "detail": f"Summarized {len(items)} calendar event(s) | timed={timed_count}",
                "calendar_id": resolved_calendar_id,
                "days_ahead": max(1, int(days_ahead or 1)),
                "time_min": payload.get("time_min") or window["time_min"],
                "time_max": payload.get("time_max") or window["time_max"],
                "event_count": len(items),
                "timed_event_count": timed_count,
                "items": items,
                "highlights": [self._calendar_highlight(item) for item in items[:3]],
                "next_page_token": payload.get("next_page_token"),
                "artifacts": artifacts,
                "context_pack": build_context_pack(
                    workflow="calendar_agenda",
                    status="completed",
                    summary=(
                        f"Calendar agenda context for {resolved_calendar_id}"
                        f" with {len(items)} event(s) over {max(1, int(days_ahead or 1))} day(s)."
                    ),
                    artifacts=artifacts,
                    scope=resolved_scope,
                ),
            }
            return self._record_workflow_result("calendar_agenda", result)
        except Exception as exc:
            return self._record_workflow_result(
                "calendar_agenda",
                {
                    "status": "failed",
                    "detail": f"Google Calendar agenda failed: {exc}",
                    "calendar_id": resolved_calendar_id,
                    "days_ahead": max(1, int(days_ahead or 1)),
                    "event_count": 0,
                    "timed_event_count": 0,
                    "items": [],
                    "highlights": [],
                    "next_page_token": None,
                },
            )

    def create_calendar_event(
        self,
        *,
        summary: str,
        start: str,
        end: str,
        description: str = "",
        location: str = "",
        attendees: list[str] | None = None,
        calendar_id: str = "primary",
        confirmed: bool = False,
        context_scope: dict[str, Any] | None = None,
        evidence_artifacts: list[dict[str, Any]] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("google_calendar")
        resolved_summary = str(summary or "").strip()
        resolved_start = str(start or "").strip()
        resolved_end = str(end or "").strip()
        resolved_description = str(description or "").strip()
        resolved_location = str(location or "").strip()
        resolved_calendar_id = str(calendar_id or "").strip() or "primary"
        resolved_attendees = [str(item).strip() for item in list(attendees or []) if str(item).strip()]
        resolved_scope = normalize_context_scope(context_scope)
        artifacts = [dict(item) for item in list(evidence_artifacts or []) if isinstance(item, dict)]
        artifacts.append(
            calendar_event_draft_artifact(
                summary=resolved_summary,
                start=resolved_start,
                end=resolved_end,
                location=resolved_location,
                attendees=resolved_attendees,
                scope=resolved_scope,
            )
        )
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="create_calendar_event",
                connector_state=connector_state,
                detail=f"Google Calendar connector is not ready: {connector_state.detail}",
                extra={"calendar_id": resolved_calendar_id, "summary": resolved_summary},
            )
        if not resolved_summary or not resolved_start or not resolved_end:
            return self._record_workflow_result(
                "create_calendar_event",
                {
                    "status": "failed",
                    "detail": "create_calendar_event requires summary, start, and end.",
                    "calendar_id": resolved_calendar_id,
                    "summary": resolved_summary,
                    "start": resolved_start,
                    "end": resolved_end,
                },
            )
        if not bool(confirmed):
            return self._record_workflow_result(
                "create_calendar_event",
                {
                    "status": "needs_confirmation",
                    "detail": f"Calendar event {resolved_summary} is ready but not confirmed.",
                    "calendar_id": resolved_calendar_id,
                    "summary": resolved_summary,
                    "start": resolved_start,
                    "end": resolved_end,
                    "description": resolved_description,
                    "location": resolved_location,
                    "attendees": resolved_attendees,
                    "confirmation_required": True,
                    "confirmed": False,
                    "artifacts": artifacts,
                    "context_pack": build_context_pack(
                        workflow="create_calendar_event",
                        status="needs_confirmation",
                        summary=f"Calendar event preview for {resolved_summary}.",
                        artifacts=artifacts,
                        scope=resolved_scope,
                        recommendations=["Review the event details, then confirm before creating it."],
                    ),
                },
            )
        self._emit_progress(
            "OFFICE_CREATE_CALENDAR_EVENT",
            "Calendar event creation started.",
            {
                "calendar_id": resolved_calendar_id,
                "summary": resolved_summary,
                "start": resolved_start,
            },
        )
        try:
            event_payload = self.google_workspace.calendar_create_event(
                calendar_id=resolved_calendar_id,
                summary=resolved_summary,
                start=resolved_start,
                end=resolved_end,
                description=resolved_description,
                location=resolved_location,
                attendees=resolved_attendees,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
            event = self._normalize_calendar_event(event_payload)
            event_artifact = calendar_event_artifact(event, scope=resolved_scope)
            result = {
                "status": "completed",
                "detail": f"Created calendar event {event.get('summary') or resolved_summary}.",
                "calendar_id": resolved_calendar_id,
                "event_id": str(event.get("id") or "").strip(),
                "event": event,
                "summary": str(event.get("summary") or resolved_summary).strip(),
                "start": str(event.get("start") or resolved_start).strip(),
                "end": str(event.get("end") or resolved_end).strip(),
                "location": str(event.get("location") or resolved_location).strip(),
                "attendees": resolved_attendees,
                "html_link": str(event.get("html_link") or "").strip(),
                "confirmed": True,
                "artifacts": [*artifacts, event_artifact],
                "context_pack": build_context_pack(
                    workflow="create_calendar_event",
                    status="completed",
                    summary=f"Created calendar event {event.get('summary') or resolved_summary}.",
                    artifacts=[*artifacts, event_artifact],
                    scope=resolved_scope,
                ),
            }
            return self._record_workflow_result("create_calendar_event", result)
        except Exception as exc:
            return self._record_workflow_result(
                "create_calendar_event",
                {
                    "status": "failed",
                    "detail": f"Google Calendar create_event failed: {exc}",
                    "calendar_id": resolved_calendar_id,
                    "summary": resolved_summary,
                    "start": resolved_start,
                    "end": resolved_end,
                    "description": resolved_description,
                    "location": resolved_location,
                    "attendees": resolved_attendees,
                },
            )

    def create_reminder(
        self,
        *,
        title: str,
        due_at: str,
        priority: str = "normal",
        source: str = "chat",
        confirmed: bool = False,
        context_scope: dict[str, Any] | None = None,
        evidence_artifacts: list[dict[str, Any]] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        del timeout_seconds
        resolved_title = str(title or "").strip()
        resolved_due_at = str(due_at or "").strip()
        resolved_priority = str(priority or "").strip().lower() or "normal"
        if resolved_priority not in {"low", "normal", "high", "urgent"}:
            resolved_priority = "normal"
        resolved_source = str(source or "").strip() or "chat"
        resolved_scope = normalize_context_scope(context_scope)
        preview_item = {
            "id": f"reminder-preview:{resolved_title}:{resolved_due_at}",
            "title": resolved_title,
            "due_at": resolved_due_at,
            "priority": resolved_priority,
            "source": resolved_source,
            "status": "pending" if not confirmed else "open",
        }
        artifacts = [dict(item) for item in list(evidence_artifacts or []) if isinstance(item, dict)]
        artifacts.append(reminder_artifact(preview_item, scope=resolved_scope))
        if not resolved_title or not resolved_due_at:
            return self._record_workflow_result(
                "create_reminder",
                {
                    "status": "failed",
                    "detail": "create_reminder requires title and due_at.",
                    "title": resolved_title,
                    "due_at": resolved_due_at,
                    "priority": resolved_priority,
                },
            )
        if not bool(confirmed):
            return self._record_workflow_result(
                "create_reminder",
                {
                    "status": "needs_confirmation",
                    "detail": f"Reminder {resolved_title} is ready but not confirmed.",
                    "title": resolved_title,
                    "due_at": resolved_due_at,
                    "priority": resolved_priority,
                    "source": resolved_source,
                    "confirmation_required": True,
                    "confirmed": False,
                    "artifacts": artifacts,
                    "context_pack": build_context_pack(
                        workflow="create_reminder",
                        status="needs_confirmation",
                        summary=f"Reminder preview for {resolved_title}.",
                        artifacts=artifacts,
                        scope=resolved_scope,
                        recommendations=["Review the reminder, then confirm before saving it."],
                    ),
                },
            )
        reminder_id = f"reminder-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        reminder = {
            "id": reminder_id,
            "title": resolved_title,
            "due_at": resolved_due_at,
            "priority": resolved_priority,
            "source": resolved_source,
            "status": "open",
            "created_at": _utc_now(),
            "scope": resolved_scope,
        }
        reminders = self._read_reminders()
        reminders.append(reminder)
        self._write_reminders(reminders)
        saved_artifact = reminder_artifact(reminder, scope=resolved_scope)
        result = {
            "status": "completed",
            "detail": f"Created reminder {resolved_title}.",
            "reminder": reminder,
            "reminder_id": reminder_id,
            "title": resolved_title,
            "due_at": resolved_due_at,
            "priority": resolved_priority,
            "source": resolved_source,
            "confirmed": True,
            "artifacts": [*artifacts, saved_artifact],
            "context_pack": build_context_pack(
                workflow="create_reminder",
                status="completed",
                summary=f"Created reminder {resolved_title}.",
                artifacts=[*artifacts, saved_artifact],
                scope=resolved_scope,
            ),
        }
        return self._record_workflow_result("create_reminder", result)

    def list_reminders(self, *, status: str = "open", limit: int = 10) -> dict[str, Any]:
        resolved_status = str(status or "open").strip().lower()
        reminders = [dict(item) for item in self._read_reminders() if isinstance(item, dict)]
        if resolved_status and resolved_status != "all":
            reminders = [item for item in reminders if str(item.get("status") or "open").strip().lower() == resolved_status]
        reminders.sort(key=lambda item: (str(item.get("due_at") or ""), str(item.get("priority") or ""), str(item.get("title") or "")))
        return {
            "status": "completed",
            "detail": f"Loaded {len(reminders)} office reminder(s).",
            "items": reminders[: max(1, min(int(limit or 10), 50))],
            "reminder_count": len(reminders),
        }

    def meeting_notes_summary(
        self,
        *,
        transcript: str,
        title: str = "",
        source: str = "chat",
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        del timeout_seconds
        resolved_transcript = str(transcript or "").strip()
        resolved_title = str(title or "").strip() or "Meeting notes"
        resolved_source = str(source or "").strip() or "chat"
        resolved_scope = normalize_context_scope(context_scope)
        if not resolved_transcript:
            return self._record_workflow_result(
                "meeting_notes_summary",
                {
                    "status": "failed",
                    "detail": "meeting_notes_summary requires transcript text.",
                    "title": resolved_title,
                    "source": resolved_source,
                },
            )
        lines = self._meeting_note_lines(resolved_transcript)
        decisions = self._meeting_note_matches(
            lines,
            ("decision", "decided", "quyet dinh", "chot", "agree", "agreed", "thong nhat"),
            limit=6,
        )
        action_items = self._meeting_note_matches(
            lines,
            ("action", "todo", "follow up", "owner", "can lam", "viec can lam", "assign", "deadline"),
            limit=8,
        )
        risks = self._meeting_note_matches(
            lines,
            ("risk", "blocker", "issue", "problem", "rui ro", "van de", "blocked", "delay"),
            limit=6,
        )
        key_points = self._meeting_key_points(lines, decisions=decisions, action_items=action_items, risks=risks)
        summary = " ".join(key_points[:3]) if key_points else resolved_transcript[:300]
        item = {
            "id": f"meeting-notes-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}",
            "title": resolved_title,
            "summary": summary,
            "source": resolved_source,
            "decision_count": len(decisions),
            "action_item_count": len(action_items),
            "risk_count": len(risks),
        }
        artifact = meeting_notes_artifact(item, scope=resolved_scope)
        result = {
            "status": "completed",
            "detail": (
                f"Summarized meeting notes | decisions={len(decisions)}"
                f" | actions={len(action_items)} | risks={len(risks)}"
            ),
            "title": resolved_title,
            "source": resolved_source,
            "summary": summary,
            "key_points": key_points,
            "decisions": decisions,
            "action_items": action_items,
            "risks": risks,
            "transcript_chars": len(resolved_transcript),
            "artifacts": [artifact],
            "context_pack": build_context_pack(
                workflow="meeting_notes_summary",
                status="completed",
                summary=f"Meeting notes summary for {resolved_title}.",
                artifacts=[artifact],
                scope=resolved_scope,
                recommendations=["Turn action items into reminders or calendar events when deadlines are explicit."],
            ),
        }
        return self._record_workflow_result("meeting_notes_summary", result)

    def compose_document(
        self,
        *,
        title: str,
        brief: str,
        document_type: str = "document",
        audience: str = "",
        tone: str = "professional",
        source: str = "chat",
        context_scope: dict[str, Any] | None = None,
        evidence_artifacts: list[dict[str, Any]] | None = None,
        write_to_drive: bool = False,
        drive_file_name: str = "",
        drive_parent_id: str = "",
        drive_mime_type: str = "text/markdown",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_title = str(title or "").strip() or "Office document draft"
        resolved_brief = str(brief or "").strip()
        resolved_document_type = str(document_type or "").strip().lower() or "document"
        if resolved_document_type not in {"document", "announcement", "proposal", "memo", "outline"}:
            resolved_document_type = "document"
        resolved_audience = str(audience or "").strip()
        resolved_tone = str(tone or "").strip().lower() or "professional"
        resolved_source = str(source or "").strip() or "chat"
        resolved_write_to_drive = bool(write_to_drive)
        resolved_drive_file_name = str(drive_file_name or "").strip() or f"{resolved_title}.md"
        resolved_drive_parent_id = str(drive_parent_id or "").strip()
        resolved_drive_mime_type = str(drive_mime_type or "").strip() or "text/markdown"
        resolved_scope = normalize_context_scope(context_scope)
        if not resolved_brief:
            return self._record_workflow_result(
                "compose_document",
                {
                    "status": "failed",
                    "detail": "compose_document requires brief text.",
                    "title": resolved_title,
                    "document_type": resolved_document_type,
                    "audience": resolved_audience,
                    "tone": resolved_tone,
                },
            )
        body_text = self._compose_document_body(
            title=resolved_title,
            brief=resolved_brief,
            document_type=resolved_document_type,
            audience=resolved_audience,
            tone=resolved_tone,
        )
        word_count = len([part for part in body_text.split() if part.strip()])
        item = {
            "id": f"document-draft-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}",
            "title": resolved_title,
            "body_text": body_text,
            "document_type": resolved_document_type,
            "audience": resolved_audience,
            "tone": resolved_tone,
            "word_count": word_count,
            "source": resolved_source,
        }
        artifacts = [dict(item) for item in list(evidence_artifacts or []) if isinstance(item, dict)]
        artifact = document_draft_artifact(item, scope=resolved_scope)
        artifacts.append(artifact)
        drive_file: dict[str, Any] | None = None
        drive_write_status = "not_requested"
        detail = f"Composed {resolved_document_type} draft {resolved_title}."
        if resolved_write_to_drive:
            connector_state = self._connector_state("google_drive")
            if connector_state.status != "ready":
                drive_write_status = "blocked"
                detail = (
                    f"{detail} Drive export skipped because Google Drive connector is not ready: "
                    f"{connector_state.detail}"
                )
            else:
                try:
                    drive_payload = self.google_workspace.drive_create_text_file(
                        name=resolved_drive_file_name,
                        content=body_text,
                        parent_id=resolved_drive_parent_id,
                        mime_type=resolved_drive_mime_type,
                        timeout_seconds=max(5, int(timeout_seconds or 20)),
                    )
                    drive_file = self._normalize_drive_file(drive_payload)
                    artifacts.append(drive_file_artifact(drive_file, scope=resolved_scope))
                    drive_write_status = "completed"
                    detail = f"{detail} Saved report to Drive as {drive_file.get('name') or resolved_drive_file_name}."
                except Exception as exc:
                    drive_write_status = "failed"
                    detail = f"{detail} Drive export failed: {exc}"
        result = {
            "status": "completed",
            "detail": detail,
            "title": resolved_title,
            "document_type": resolved_document_type,
            "audience": resolved_audience,
            "tone": resolved_tone,
            "body_text": body_text,
            "word_count": word_count,
            "source": resolved_source,
            "write_to_drive": resolved_write_to_drive,
            "drive_write_status": drive_write_status,
            "drive_file": dict(drive_file or {}),
            "artifacts": artifacts,
            "context_pack": build_context_pack(
                workflow="compose_document",
                status="completed",
                summary=f"Document draft for {resolved_title}.",
                artifacts=artifacts,
                scope=resolved_scope,
                recommendations=["Review tone, facts, and sensitive details before sending or publishing."],
            ),
        }
        return self._record_workflow_result("compose_document", result)

    def meeting_prep(
        self,
        *,
        event_id: str = "",
        calendar_id: str = "primary",
        days_ahead: int = 7,
        email_query: str = "",
        email_max_results: int = 5,
        drive_query: str = "",
        drive_page_size: int = 5,
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        connector_state = self._connector_state("google_calendar")
        resolved_calendar_id = str(calendar_id or "").strip() or "primary"
        resolved_event_id = str(event_id or "").strip()
        resolved_scope = normalize_context_scope(context_scope)
        if connector_state.status != "ready":
            return self._blocked_result(
                workflow="meeting_prep",
                connector_state=connector_state,
                detail=f"Google Calendar connector is not ready: {connector_state.detail}",
                extra={"calendar_id": resolved_calendar_id, "event_id": resolved_event_id},
            )
        self._emit_progress(
            "OFFICE_MEETING_PREP",
            "Meeting prep started.",
            {
                "calendar_id": resolved_calendar_id,
                "event_id": resolved_event_id,
                "days_ahead": max(1, int(days_ahead or 7)),
            },
        )
        try:
            selected_event = self._select_meeting_event(
                event_id=resolved_event_id,
                calendar_id=resolved_calendar_id,
                days_ahead=days_ahead,
                timeout_seconds=timeout_seconds,
            )
        except Exception as exc:
            return self._record_workflow_result(
                "meeting_prep",
                {
                    "status": "failed",
                    "detail": f"Meeting prep failed while resolving the event: {exc}",
                    "calendar_id": resolved_calendar_id,
                    "event_id": resolved_event_id,
                    "meeting_found": False,
                    "meeting_event": {},
                    "email_triage": {},
                    "drive_summary": {},
                    "checklist": [],
                },
            )
        if not selected_event:
            return self._record_workflow_result(
                "meeting_prep",
                {
                    "status": "completed",
                    "detail": "No upcoming meeting was found for the requested window.",
                    "calendar_id": resolved_calendar_id,
                    "event_id": resolved_event_id,
                    "meeting_found": False,
                    "meeting_event": {},
                    "email_triage": {},
                    "drive_summary": {},
                    "checklist": ["No meeting found in the selected window."],
                },
            )
        meeting_event = self._normalize_calendar_event(selected_event)
        resolved_email_query = str(email_query or "").strip() or self._default_meeting_email_query(meeting_event)
        resolved_drive_query = str(drive_query or "").strip() or self._default_meeting_drive_query(meeting_event)
        email_payload = self.email_triage(
            query=resolved_email_query,
            max_results=email_max_results,
            context_scope=resolved_scope,
            timeout_seconds=timeout_seconds,
        )
        drive_payload = self.drive_summary(
            query=resolved_drive_query,
            page_size=drive_page_size,
            context_scope=resolved_scope,
            timeout_seconds=timeout_seconds,
        )
        artifacts = [calendar_event_artifact(meeting_event, scope=resolved_scope)]
        artifacts.extend([dict(item) for item in list(email_payload.get("artifacts") or []) if isinstance(item, dict)])
        artifacts.extend([dict(item) for item in list(drive_payload.get("artifacts") or []) if isinstance(item, dict)])
        checklist = self._meeting_prep_checklist(
            meeting_event=meeting_event,
            email_payload=email_payload,
            drive_payload=drive_payload,
        )
        status = self._combine_workflow_statuses(
            "completed",
            str(email_payload.get("status") or ""),
            str(drive_payload.get("status") or ""),
        )
        result = {
            "status": status,
            "detail": (
                f"Meeting prep ready"
                f" | event={meeting_event.get('summary') or 'unknown'}"
                f" | email={email_payload.get('status') or 'unknown'}"
                f" | drive={drive_payload.get('status') or 'unknown'}"
            ),
            "calendar_id": resolved_calendar_id,
            "event_id": str(meeting_event.get("id") or ""),
            "meeting_found": True,
            "meeting_event": meeting_event,
            "email_query": resolved_email_query,
            "drive_query": resolved_drive_query,
            "email_triage": email_payload,
            "drive_summary": drive_payload,
            "checklist": checklist,
            "artifacts": artifacts,
            "context_pack": build_context_pack(
                workflow="meeting_prep",
                status=status,
                summary=(
                    f"Meeting prep context for {meeting_event.get('summary') or 'meeting'}"
                    f" with {len(artifacts)} artifact(s)."
                ),
                artifacts=artifacts,
                scope=resolved_scope,
                recommendations=checklist,
            ),
        }
        return self._record_workflow_result("meeting_prep", result)

    def daily_brief(
        self,
        *,
        email_query: str = "",
        email_max_results: int = 6,
        drive_query: str = "",
        drive_page_size: int = 6,
        drive_modified_within_days: int = 7,
        calendar_id: str = "primary",
        calendar_days_ahead: int = 1,
        calendar_max_results: int = 8,
        context_scope: dict[str, Any] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_scope = normalize_context_scope(context_scope)
        self._emit_progress(
            "OFFICE_DAILY_BRIEF",
            "Daily brief started.",
            {
                "email_max_results": int(email_max_results or 6),
                "drive_page_size": int(drive_page_size or 6),
                "calendar_max_results": int(calendar_max_results or 8),
            },
        )
        email_payload = self.email_triage(
            query=email_query,
            max_results=email_max_results,
            context_scope=resolved_scope,
            timeout_seconds=timeout_seconds,
        )
        drive_payload = self.drive_summary(
            query=drive_query,
            page_size=drive_page_size,
            modified_within_days=drive_modified_within_days,
            context_scope=resolved_scope,
            timeout_seconds=timeout_seconds,
        )
        calendar_payload = self.calendar_agenda(
            calendar_id=calendar_id,
            days_ahead=calendar_days_ahead,
            max_results=calendar_max_results,
            context_scope=resolved_scope,
            timeout_seconds=timeout_seconds,
        )
        reminders_payload = self.list_reminders(status="open", limit=5)
        status = self._combine_workflow_statuses(
            str(email_payload.get("status") or ""),
            str(drive_payload.get("status") or ""),
            str(calendar_payload.get("status") or ""),
        )
        recommendations: list[str] = []
        if int(email_payload.get("attention_count") or 0) > 0:
            recommendations.append("Review high-attention inbox threads first.")
        if int(drive_payload.get("file_count") or 0) > 0:
            recommendations.append("Open recently modified Drive files before drafting replies.")
        if int(calendar_payload.get("event_count") or 0) > 0:
            recommendations.append("Check upcoming calendar events before committing to follow-ups.")
        if int(reminders_payload.get("reminder_count") or 0) > 0:
            recommendations.append("Review open reminders and deadlines before scheduling new commitments.")
        if not recommendations:
            recommendations.append("Connect Gmail, Drive, or Calendar to unlock a richer office brief.")
        artifacts = []
        artifacts.extend([dict(item) for item in list(email_payload.get("artifacts") or []) if isinstance(item, dict)])
        artifacts.extend([dict(item) for item in list(drive_payload.get("artifacts") or []) if isinstance(item, dict)])
        artifacts.extend([dict(item) for item in list(calendar_payload.get("artifacts") or []) if isinstance(item, dict)])
        artifacts.extend([reminder_artifact(dict(item), scope=resolved_scope) for item in list(reminders_payload.get("items") or [])])
        result = {
            "status": status,
            "detail": (
                f"Daily brief built"
                f" | email={email_payload.get('status') or 'unknown'}"
                f" | drive={drive_payload.get('status') or 'unknown'}"
                f" | calendar={calendar_payload.get('status') or 'unknown'}"
            ),
            "recommendations": recommendations,
            "email_triage": email_payload,
            "drive_summary": drive_payload,
            "calendar_agenda": calendar_payload,
            "reminders": reminders_payload,
            "focus_items": {
                "emails": list(email_payload.get("highlights") or [])[:3],
                "drive_files": list(drive_payload.get("highlights") or [])[:3],
                "calendar_events": list(calendar_payload.get("highlights") or [])[:3],
                "reminders": list(reminders_payload.get("items") or [])[:3],
            },
            "calendar_status": str(calendar_payload.get("status") or "unknown"),
            "artifacts": artifacts,
            "context_pack": build_context_pack(
                workflow="daily_brief",
                status=status,
                summary="Combined office daily brief context pack.",
                artifacts=artifacts,
                scope=resolved_scope,
                recommendations=recommendations,
            ),
        }
        return self._record_workflow_result("daily_brief", result)

    def module_manifest(self) -> ModuleManifest:
        return ModuleManifest(
            module_name="office_assistant",
            module_version="0.1.0",
            enabled=True,
            owner="office-assistant",
            capabilities=[
                CapabilityDescriptor(
                    name="office_assistant.status",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=20,
                    failure_categories=["verification_failed"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail"]},
                    retry_policy="none",
                    observability_events=["office_assistant.snapshot"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.email_triage",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
                    output_schema={"type": "object", "required": ["status", "detail", "items"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.email_triage"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.drive_summary",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
                    output_schema={"type": "object", "required": ["status", "detail", "items"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.drive_summary"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.email_stats_today",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
                    output_schema={"type": "object", "required": ["status", "detail", "stats"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.email_stats_today"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.calendar_agenda",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "properties": {"calendar_id": {"type": "string"}}},
                    output_schema={"type": "object", "required": ["status", "detail", "items"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.calendar_agenda"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.create_calendar_event",
                    risk_class="external_write",
                    dry_run_supported=False,
                    confirmation_required=True,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={
                        "type": "object",
                        "required": ["summary", "start", "end"],
                        "properties": {
                            "summary": {"type": "string"},
                            "start": {"type": "string"},
                            "end": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                        },
                    },
                    output_schema={"type": "object", "required": ["status", "detail", "summary", "start", "end"]},
                    retry_policy="manual_review",
                    observability_events=["office_assistant.create_calendar_event"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.create_reminder",
                    risk_class="local_write",
                    dry_run_supported=False,
                    confirmation_required=True,
                    timeout_seconds=20,
                    failure_categories=["verification_failed"],
                    input_schema={
                        "type": "object",
                        "required": ["title", "due_at"],
                        "properties": {
                            "title": {"type": "string"},
                            "due_at": {"type": "string"},
                            "priority": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                        },
                    },
                    output_schema={"type": "object", "required": ["status", "detail", "title", "due_at"]},
                    retry_policy="manual_review",
                    observability_events=["office_assistant.create_reminder"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.meeting_notes_summary",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={
                        "type": "object",
                        "required": ["transcript"],
                        "properties": {
                            "title": {"type": "string"},
                            "transcript": {"type": "string"},
                        },
                    },
                    output_schema={"type": "object", "required": ["status", "summary", "action_items"]},
                    retry_policy="none",
                    observability_events=["office_assistant.meeting_notes_summary"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.compose_document",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=30,
                    failure_categories=["verification_failed"],
                    input_schema={
                        "type": "object",
                        "required": ["brief"],
                        "properties": {
                            "title": {"type": "string"},
                            "brief": {"type": "string"},
                            "document_type": {"type": "string"},
                            "audience": {"type": "string"},
                            "tone": {"type": "string"},
                            "write_to_drive": {"type": "boolean"},
                            "drive_file_name": {"type": "string"},
                            "drive_parent_id": {"type": "string"},
                        },
                    },
                    output_schema={"type": "object", "required": ["status", "title", "body_text"]},
                    retry_policy="none",
                    observability_events=["office_assistant.compose_document"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.meeting_prep",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=90,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "properties": {"event_id": {"type": "string"}}},
                    output_schema={"type": "object", "required": ["status", "detail", "meeting_event"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.meeting_prep"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.send_test_email",
                    risk_class="external_write",
                    dry_run_supported=False,
                    confirmation_required=True,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={
                        "type": "object",
                        "properties": {
                            "recipient": {"type": "string"},
                            "subject": {"type": "string"},
                            "body_text": {"type": "string"},
                        },
                    },
                    output_schema={"type": "object", "required": ["status", "detail", "recipient", "subject"]},
                    retry_policy="manual_review",
                    observability_events=["office_assistant.send_test_email"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.draft_reply",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object", "required": ["message_id"]},
                    output_schema={"type": "object", "required": ["status", "detail", "draft"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.draft_reply"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.send_email",
                    risk_class="external_write",
                    dry_run_supported=False,
                    confirmation_required=True,
                    timeout_seconds=60,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={
                        "type": "object",
                        "required": ["recipient", "subject", "body_text"],
                        "properties": {
                            "recipient": {"type": "string"},
                            "subject": {"type": "string"},
                            "body_text": {"type": "string"},
                            "confirmed": {"type": "boolean"},
                        },
                    },
                    output_schema={"type": "object", "required": ["status", "detail", "recipient", "subject"]},
                    retry_policy="manual_review",
                    observability_events=["office_assistant.send_email"],
                ),
                CapabilityDescriptor(
                    name="office_assistant.daily_brief",
                    risk_class="read_only",
                    dry_run_supported=True,
                    confirmation_required=False,
                    timeout_seconds=90,
                    failure_categories=["tool_unavailable", "external_service", "permission_denied", "timeout"],
                    input_schema={"type": "object"},
                    output_schema={"type": "object", "required": ["status", "detail", "focus_items"]},
                    retry_policy="bounded_backoff",
                    observability_events=["office_assistant.daily_brief"],
                ),
            ],
            health_endpoint="office_assistant.health_snapshot",
            task_types=[
                "office_assistant.status",
                "office_assistant.email_triage",
                "office_assistant.drive_summary",
                "office_assistant.email_stats_today",
                "office_assistant.calendar_agenda",
                "office_assistant.create_calendar_event",
                "office_assistant.create_reminder",
                "office_assistant.meeting_notes_summary",
                "office_assistant.compose_document",
                "office_assistant.meeting_prep",
                "office_assistant.send_test_email",
                "office_assistant.draft_reply",
                "office_assistant.send_email",
                "office_assistant.daily_brief",
            ],
            status="available",
            auth_status="partial",
        )

    def health_snapshot(self) -> HealthSnapshot:
        runtime = self.snapshot()
        return HealthSnapshot(
            status=str(runtime.get("status") or "unknown"),
            available=bool(runtime.get("available")),
            updated_at=str(runtime.get("updated_at") or None),
            detail=str(runtime.get("detail") or ""),
            counters=dict(runtime.get("counters") or {}),
            evidence={
                "google_workspace": runtime.get("google_workspace") or {},
                "last_activity": runtime.get("last_activity") or {},
            },
        )

    def _connector_state(self, connector_name: str) -> Any:
        try:
            return self.google_workspace.status(connector_name)
        except Exception:
            snapshot = self.google_workspace.snapshot()
            statuses = self._connector_status_map(snapshot)
            details = self._connector_detail_map(snapshot)
            labels = {
                "gmail": "Gmail",
                "google_drive": "Google Drive",
                "google_calendar": "Google Calendar",
            }
            return SimpleNamespace(
                name=connector_name,
                label=labels.get(connector_name, connector_name.replace("_", " ").title()),
                status=statuses.get(connector_name, "missing"),
                detail=details.get(connector_name, "Connector status is unavailable."),
            )

    @staticmethod
    def _connector_status_map(snapshot: dict[str, Any]) -> dict[str, str]:
        items = list(snapshot.get("items") or [])
        return {
            str(dict(item).get("name") or "").strip(): str(dict(item).get("status") or "missing").strip()
            for item in items
            if str(dict(item).get("name") or "").strip()
        }

    @staticmethod
    def _connector_detail_map(snapshot: dict[str, Any]) -> dict[str, str]:
        items = list(snapshot.get("items") or [])
        return {
            str(dict(item).get("name") or "").strip(): str(dict(item).get("detail") or "").strip()
            for item in items
            if str(dict(item).get("name") or "").strip()
        }

    def _blocked_result(
        self,
        *,
        workflow: str,
        connector_state: Any,
        detail: str,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "status": "blocked",
            "detail": detail,
            "connector": {
                "name": str(getattr(connector_state, "name", "") or ""),
                "label": str(getattr(connector_state, "label", "") or ""),
                "status": str(getattr(connector_state, "status", "") or ""),
            },
        }
        if extra:
            payload.update(extra)
        return self._record_workflow_result(workflow, payload)

    def _record_workflow_result(self, workflow: str, payload: dict[str, Any]) -> dict[str, Any]:
        recorded_at = _utc_now()
        record_id = f"{workflow}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        record, path = write_action_audit_record(
            records_dir=self.records_dir,
            module_name="office_assistant",
            workflow=workflow,
            record_id=record_id,
            recorded_at=recorded_at,
            payload=payload,
            risk_class=self._workflow_risk_class(workflow, payload),
        )
        state = self._read_state()
        workflow_counts = dict(state.get("workflow_counts") or {})
        workflow_counts[workflow] = int(workflow_counts.get(workflow) or 0) + 1
        if str(record.get("status") or "") == "failed":
            failure_count = int(state.get("failure_count") or 0) + 1
        else:
            failure_count = int(state.get("failure_count") or 0)
        next_state = {
            "updated_at": recorded_at,
            "last_workflow": workflow,
            "last_status": str(record.get("status") or ""),
            "last_detail": str(record.get("detail") or ""),
            "last_record_path": str(path),
            "workflow_counts": workflow_counts,
            "failure_count": failure_count,
        }
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(next_state, ensure_ascii=False, indent=2), encoding="utf-8")
        self._emit_progress(
            self._workflow_step_name(workflow),
            f"{workflow} {record.get('status') or 'updated'}.",
            {
                "workflow": workflow,
                "status": record.get("status") or "",
                "record_id": record_id,
                "detail": record.get("detail") or "",
            },
        )
        response = dict(payload)
        response["record_id"] = record_id
        response["audit_record_path"] = str(path)
        response["updated_at"] = str(record.get("updated_at") or recorded_at)
        return response

    def _read_state(self) -> dict[str, Any]:
        if not self.state_path.exists():
            return {}
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _read_reminders(self) -> list[dict[str, Any]]:
        if not self.reminders_path.exists():
            return []
        try:
            payload = json.loads(self.reminders_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return []
        if isinstance(payload, list):
            return [dict(item) for item in payload if isinstance(item, dict)]
        if isinstance(payload, dict):
            return [dict(item) for item in list(payload.get("items") or []) if isinstance(item, dict)]
        return []

    def _write_reminders(self, reminders: list[dict[str, Any]]) -> None:
        self.reminders_path.parent.mkdir(parents=True, exist_ok=True)
        self.reminders_path.write_text(
            json.dumps([dict(item) for item in reminders], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _meeting_note_lines(transcript: str) -> list[str]:
        raw_lines: list[str] = []
        for chunk in str(transcript or "").replace("\r", "\n").split("\n"):
            for part in chunk.split(". "):
                value = str(part or "").strip(" -:\t\n.")
                if value:
                    raw_lines.append(value)
        return raw_lines

    @staticmethod
    def _meeting_note_matches(lines: list[str], keywords: tuple[str, ...], *, limit: int) -> list[str]:
        matches: list[str] = []
        for line in lines:
            normalized = line.lower()
            if any(keyword in normalized for keyword in keywords):
                matches.append(line)
            if len(matches) >= limit:
                break
        return matches

    @staticmethod
    def _meeting_key_points(
        lines: list[str],
        *,
        decisions: list[str],
        action_items: list[str],
        risks: list[str],
    ) -> list[str]:
        selected: list[str] = []
        for group in (decisions, action_items, risks, lines):
            for line in group:
                value = str(line or "").strip()
                if len(value) < 8 or value in selected:
                    continue
                selected.append(value)
                if len(selected) >= 6:
                    return selected
        return selected

    @staticmethod
    def _compose_document_body(
        *,
        title: str,
        brief: str,
        document_type: str,
        audience: str,
        tone: str,
    ) -> str:
        resolved_audience = audience or "the relevant team"
        lead_by_type = {
            "announcement": "This announcement provides the key update and next steps.",
            "proposal": "This proposal outlines the objective, rationale, and recommended next steps.",
            "memo": "This memo summarizes the context, decision points, and required follow-up.",
            "outline": "This outline organizes the main points for review and completion.",
            "document": "This document summarizes the request and turns it into a structured draft.",
        }
        sections = [
            title,
            "",
            "Purpose",
            lead_by_type.get(document_type, lead_by_type["document"]),
            f"Audience: {resolved_audience}. Tone: {tone}.",
            "",
            "Draft",
            brief,
            "",
            "Key Points",
        ]
        lines = OfficeAssistantModule._meeting_note_lines(brief)
        key_points = [line for line in lines if len(line) >= 8][:5] or [brief[:240]]
        for item in key_points:
            sections.append(f"- {item}")
        sections.extend(
            [
                "",
                "Suggested Next Steps",
                "- Review factual claims, names, dates, and commitments.",
                "- Confirm whether this should become an email, shared document, or internal post.",
            ]
        )
        return "\n".join(sections).strip()

    def _emit_progress(self, step: str, message: str, payload: dict[str, Any]) -> None:
        if self.event_emitter is None:
            return
        try:
            self.event_emitter(
                "progress",
                {
                    "step": step,
                    "message": message,
                    **payload,
                },
            )
        except Exception:
            return

    @staticmethod
    def _workflow_step_name(workflow: str) -> str:
        mapping = {
            "email_triage": "OFFICE_EMAIL_TRIAGE",
            "drive_summary": "OFFICE_DRIVE_SUMMARY",
            "email_stats_today": "OFFICE_EMAIL_STATS",
            "calendar_agenda": "OFFICE_CALENDAR_AGENDA",
            "create_calendar_event": "OFFICE_CREATE_CALENDAR_EVENT",
            "create_reminder": "OFFICE_CREATE_REMINDER",
            "meeting_notes_summary": "OFFICE_MEETING_NOTES_SUMMARY",
            "compose_document": "OFFICE_COMPOSE_DOCUMENT",
            "meeting_prep": "OFFICE_MEETING_PREP",
            "send_test_email": "OFFICE_SEND_TEST_EMAIL",
            "draft_reply": "OFFICE_DRAFT_REPLY",
            "send_email": "OFFICE_SEND_EMAIL",
            "daily_brief": "OFFICE_DAILY_BRIEF",
        }
        return mapping.get(workflow, "OFFICE_ASSISTANT")

    @staticmethod
    def _workflow_risk_class(workflow: str, payload: dict[str, Any] | None = None) -> str:
        resolved_payload = dict(payload or {})
        if workflow in {"send_email", "send_test_email", "create_calendar_event"}:
            return "external_write"
        if workflow == "compose_document" and dict(resolved_payload.get("drive_file") or {}):
            return "external_write"
        if workflow in {"create_reminder"}:
            return "local_write"
        return "read_only"

    @staticmethod
    def _header_value(headers: list[dict[str, Any]], target_name: str) -> str:
        target = str(target_name or "").strip().lower()
        for item in headers:
            name = str(dict(item).get("name") or "").strip().lower()
            if name == target:
                return str(dict(item).get("value") or "").strip()
        return ""

    def _normalize_gmail_message(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = dict(payload.get("payload") or {})
        headers = list(body.get("headers") or [])
        label_ids = [str(item).strip() for item in list(payload.get("labelIds") or []) if str(item).strip()]
        subject = self._header_value(headers, "subject") or "(No subject)"
        sender = self._header_value(headers, "from")
        recipient = self._header_value(headers, "to")
        internal_date = self._epoch_millis_to_iso(payload.get("internalDate"))
        unread = "UNREAD" in label_ids
        important = "IMPORTANT" in label_ids
        starred = "STARRED" in label_ids
        has_attachments = self._gmail_has_attachments(body)
        snippet = str(payload.get("snippet") or "").strip()
        category = "unknown"
        for label in label_ids:
            if label.startswith("CATEGORY_"):
                category = label.replace("CATEGORY_", "").lower()
                break
        attention_reasons: list[str] = []
        subject_upper = subject.upper()
        snippet_lower = snippet.lower()
        if unread:
            attention_reasons.append("unread")
        if important:
            attention_reasons.append("important")
        if starred:
            attention_reasons.append("starred")
        if has_attachments:
            attention_reasons.append("attachment")
        if "ACTION REQUIRED" in subject_upper or "URGENT" in subject_upper:
            attention_reasons.append("urgent_subject")
        if "follow up" in snippet_lower or "deadline" in snippet_lower:
            attention_reasons.append("follow_up_signal")
        priority_score = (
            (3 if unread else 0)
            + (2 if important else 0)
            + (1 if starred else 0)
            + (1 if has_attachments else 0)
            + (2 if "urgent_subject" in attention_reasons else 0)
            + (1 if "follow_up_signal" in attention_reasons else 0)
        )
        return {
            "id": str(payload.get("id") or "").strip(),
            "thread_id": str(payload.get("threadId") or "").strip(),
            "subject": subject,
            "from": sender,
            "to": recipient,
            "date": self._header_value(headers, "date"),
            "internal_date": internal_date,
            "snippet": snippet,
            "label_ids": label_ids,
            "category": category,
            "unread": unread,
            "important": important,
            "starred": starred,
            "has_attachments": has_attachments,
            "needs_attention": priority_score >= 3 or "urgent_subject" in attention_reasons,
            "priority_score": priority_score,
            "attention_reasons": attention_reasons,
            "web_url": self._gmail_web_url(str(payload.get("id") or "").strip()),
            "status": "completed",
            "detail": "",
        }

    @staticmethod
    def _gmail_has_attachments(body: dict[str, Any]) -> bool:
        filename = str(body.get("filename") or "").strip()
        if filename:
            return True
        parts = list(body.get("parts") or [])
        for part in parts:
            if OfficeAssistantModule._gmail_has_attachments(dict(part)):
                return True
        return False

    @staticmethod
    def _gmail_web_url(message_id: str) -> str:
        resolved = str(message_id or "").strip()
        if not resolved:
            return ""
        return f"https://mail.google.com/mail/u/0/#inbox/{resolved}"

    @staticmethod
    def _epoch_millis_to_iso(raw: Any) -> str:
        value = str(raw or "").strip()
        if not value.isdigit():
            return ""
        return datetime.fromtimestamp(int(value) / 1000.0, tz=timezone.utc).isoformat()

    @staticmethod
    def _email_highlight(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(item.get("id") or ""),
            "subject": str(item.get("subject") or ""),
            "from": str(item.get("from") or ""),
            "priority_score": int(item.get("priority_score") or 0),
            "attention_reasons": list(item.get("attention_reasons") or []),
            "web_url": str(item.get("web_url") or ""),
        }

    @staticmethod
    def _reply_recipient(source_message: dict[str, Any]) -> str:
        reply_to_name, reply_to_email = parseaddr(str(source_message.get("from") or ""))
        del reply_to_name
        return reply_to_email.strip()

    @staticmethod
    def _reply_subject(source_message: dict[str, Any]) -> str:
        subject = str(source_message.get("subject") or "").strip() or "(No subject)"
        if subject.lower().startswith("re:"):
            return subject
        return f"Re: {subject}"

    def _build_reply_body(
        self,
        *,
        source_message: dict[str, Any],
        instruction: str,
        tone: str,
        include_signature: bool,
        signature_text: str,
    ) -> str:
        sender_name = self._sender_display_name(str(source_message.get("from") or ""))
        greeting_target = sender_name or "there"
        summary = str(source_message.get("subject") or "").strip() or "your email"
        snippet = str(source_message.get("snippet") or "").strip()
        normalized_tone = str(tone or "").strip().lower() or "professional"
        opener = {
            "professional": f"Hi {greeting_target},",
            "friendly": f"Hi {greeting_target},",
            "concise": f"Hi {greeting_target},",
            "formal": f"Dear {greeting_target},",
        }.get(normalized_tone, f"Hi {greeting_target},")
        acknowledgment = f"Thanks for your email about {summary}."
        if snippet:
            acknowledgment += f" I saw your note: \"{snippet[:140]}\"."
        if instruction:
            action_line = instruction
        elif normalized_tone == "concise":
            action_line = "I have reviewed this and will follow up shortly."
        else:
            action_line = "I have reviewed this and will get back to you with the next steps shortly."
        closing = {
            "formal": "Best regards,",
            "friendly": "Thanks,",
            "concise": "Thanks,",
            "professional": "Best,",
        }.get(normalized_tone, "Best,")
        signature = str(signature_text or "").strip() or "JARVIS"
        lines = [
            opener,
            "",
            acknowledgment,
            action_line,
            "",
            closing,
        ]
        if include_signature:
            lines.append(signature)
        return "\n".join(lines).strip()

    @staticmethod
    def _sender_display_name(raw_sender: str) -> str:
        name, email = parseaddr(str(raw_sender or ""))
        resolved_name = str(name or "").strip()
        if resolved_name:
            return resolved_name
        local = str(email or "").split("@", 1)[0].strip()
        if local:
            return local
        return ""

    def _default_drive_query(self, modified_within_days: int) -> str:
        days = max(1, min(int(modified_within_days or 7), 30))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).replace(microsecond=0)
        cutoff_text = cutoff.isoformat().replace("+00:00", "Z")
        return f"modifiedTime > '{cutoff_text}' and trashed=false"

    @staticmethod
    def _default_test_email_recipient() -> str:
        return str(os.getenv("AUTOBOT_OFFICE_TEST_EMAIL_RECIPIENT", "") or "").strip()

    @staticmethod
    def _default_test_email_subject() -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        return f"JARVIS Office Test Email ({stamp})"

    @staticmethod
    def _default_test_email_body(*, recipient: str) -> str:
        resolved_recipient = str(recipient or "").strip() or "configured recipient"
        generated_at = _utc_now()
        return (
            "This is an automated JARVIS office test email.\n\n"
            f"Recipient: {resolved_recipient}\n"
            f"Generated at: {generated_at}\n"
            "Purpose: verify Gmail connector send flow before broader office automation.\n"
        )

    def _default_calendar_window(self, *, days_ahead: int) -> dict[str, str]:
        tzinfo = self._runtime_timezone()
        now = datetime.now(tzinfo)
        end_at = now + timedelta(days=max(1, min(int(days_ahead or 1), 14)))
        return {
            "time_min": now.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "time_max": end_at.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        }

    def _select_meeting_event(
        self,
        *,
        event_id: str,
        calendar_id: str,
        days_ahead: int,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        resolved_event_id = str(event_id or "").strip()
        if resolved_event_id:
            return self.google_workspace.calendar_get_event(
                resolved_event_id,
                calendar_id=calendar_id,
                timeout_seconds=max(5, int(timeout_seconds or 20)),
            )
        window = self._default_calendar_window(days_ahead=days_ahead)
        payload = self.google_workspace.calendar_list_events(
            calendar_id=calendar_id,
            time_min=window["time_min"],
            time_max=window["time_max"],
            max_results=10,
            timeout_seconds=max(5, int(timeout_seconds or 20)),
        )
        items = list(payload.get("events") or [])
        if not items:
            return None
        return dict(items[0])

    def _normalize_drive_file(self, payload: dict[str, Any]) -> dict[str, Any]:
        mime_type = str(payload.get("mimeType") or "").strip()
        return {
            "id": str(payload.get("id") or "").strip(),
            "name": str(payload.get("name") or "").strip(),
            "mime_type": mime_type,
            "modified_time": str(payload.get("modifiedTime") or "").strip(),
            "web_view_link": str(payload.get("webViewLink") or "").strip(),
            "category": self._drive_file_category(mime_type),
        }

    @staticmethod
    def _drive_file_category(mime_type: str) -> str:
        normalized = str(mime_type or "").strip().lower()
        if normalized == "application/vnd.google-apps.folder":
            return "folder"
        if normalized == "application/vnd.google-apps.document":
            return "document"
        if normalized == "application/vnd.google-apps.spreadsheet":
            return "spreadsheet"
        if normalized == "application/vnd.google-apps.presentation":
            return "presentation"
        if normalized == "application/pdf":
            return "pdf"
        if normalized.startswith("image/"):
            return "image"
        return "other"

    @staticmethod
    def _drive_highlight(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(item.get("id") or ""),
            "name": str(item.get("name") or ""),
            "category": str(item.get("category") or ""),
            "modified_time": str(item.get("modified_time") or ""),
            "web_view_link": str(item.get("web_view_link") or ""),
        }

    def _normalize_calendar_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        start_payload = dict(payload.get("start") or {})
        end_payload = dict(payload.get("end") or {})
        all_day = bool(start_payload.get("date") and not start_payload.get("dateTime"))
        attendees = list(payload.get("attendees") or [])
        attendee_emails = [
            str(dict(item).get("email") or "").strip()
            for item in attendees
            if str(dict(item).get("email") or "").strip()
        ]
        return {
            "id": str(payload.get("id") or "").strip(),
            "status": str(payload.get("status") or "").strip(),
            "summary": str(payload.get("summary") or "").strip() or "(Untitled event)",
            "description": str(payload.get("description") or "").strip(),
            "location": str(payload.get("location") or "").strip(),
            "html_link": str(payload.get("htmlLink") or "").strip(),
            "organizer": str(dict(payload.get("organizer") or {}).get("email") or "").strip(),
            "start": str(start_payload.get("dateTime") or start_payload.get("date") or "").strip(),
            "end": str(end_payload.get("dateTime") or end_payload.get("date") or "").strip(),
            "all_day": all_day,
            "attendee_count": len(attendees),
            "attendee_emails": attendee_emails,
            "meeting_link": self._calendar_meeting_link(payload),
        }

    @staticmethod
    def _calendar_meeting_link(payload: dict[str, Any]) -> str:
        conference = dict(payload.get("conferenceData") or {})
        entry_points = list(conference.get("entryPoints") or [])
        for item in entry_points:
            uri = str(dict(item).get("uri") or "").strip()
            if uri:
                return uri
        return ""

    @staticmethod
    def _calendar_highlight(item: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(item.get("id") or ""),
            "summary": str(item.get("summary") or ""),
            "start": str(item.get("start") or ""),
            "location": str(item.get("location") or ""),
            "meeting_link": str(item.get("meeting_link") or ""),
            "html_link": str(item.get("html_link") or ""),
        }

    def _default_meeting_email_query(self, meeting_event: dict[str, Any]) -> str:
        summary = str(meeting_event.get("summary") or "").strip()
        quoted_summary = f"\"{summary}\"" if summary else ""
        terms = " ".join(self._topic_terms(summary)[:3])
        attendee_email = ""
        for value in list(meeting_event.get("attendee_emails") or []):
            if value:
                attendee_email = str(value)
                break
        parts = [quoted_summary or terms or "newer_than:30d", "newer_than:30d"]
        if attendee_email:
            parts.append(f"({attendee_email})")
        return " ".join(part for part in parts if part).strip()

    def _default_meeting_drive_query(self, meeting_event: dict[str, Any]) -> str:
        terms = self._topic_terms(str(meeting_event.get("summary") or ""))
        if not terms:
            return self._default_drive_query(14)
        clauses = [f"name contains '{term}'" for term in terms[:3]]
        return f"({' or '.join(clauses)}) and trashed=false"

    @staticmethod
    def _topic_terms(text: str) -> list[str]:
        tokens: list[str] = []
        seen: set[str] = set()
        for raw in str(text or "").replace("-", " ").replace("_", " ").split():
            token = "".join(ch for ch in raw.lower() if ch.isalnum())
            if len(token) < 3 or token in seen:
                continue
            tokens.append(token)
            seen.add(token)
        return tokens

    def _meeting_prep_checklist(
        self,
        *,
        meeting_event: dict[str, Any],
        email_payload: dict[str, Any],
        drive_payload: dict[str, Any],
    ) -> list[str]:
        checklist = [
            f"Review the event goal: {meeting_event.get('summary') or 'meeting context'}.",
        ]
        if str(meeting_event.get("meeting_link") or "").strip():
            checklist.append("Open and verify the meeting link before the session starts.")
        if int(meeting_event.get("attendee_count") or 0) > 0:
            checklist.append("Check attendee list and note who needs follow-up.")
        if int(email_payload.get("message_count") or 0) > 0:
            checklist.append("Scan related email threads for asks, blockers, and approvals.")
        if int(drive_payload.get("file_count") or 0) > 0:
            checklist.append("Open related Drive files and confirm the latest version.")
        if not str(meeting_event.get("description") or "").strip():
            checklist.append("Capture a short agenda because the calendar event has no description.")
        return checklist

    def _runtime_timezone(self):
        timezone_name = str(getattr(self.settings, "runtime_timezone", "") or "").strip() or "UTC"
        try:
            return ZoneInfo(timezone_name)
        except Exception:
            return timezone.utc

    @staticmethod
    def _combine_workflow_statuses(*statuses: str) -> str:
        normalized = [str(status or "").strip().lower() for status in statuses if str(status or "").strip()]
        if not normalized:
            return "blocked"
        if all(status == "completed" for status in normalized):
            return "completed"
        if any(status == "completed" for status in normalized):
            return "partial"
        if all(status == "blocked" for status in normalized):
            return "blocked"
        if any(status == "failed" for status in normalized):
            return "failed"
        return normalized[0]
