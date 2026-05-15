from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ecosystem.config import get_settings
from ecosystem.domains.office import OfficeAssistantModule


@dataclass
class OfficeFlowCaseResult:
    case_id: str
    workflow: str
    status: str
    detail: str
    audit_record_path: str | None = None


@dataclass
class OfficeFlowRegressionResult:
    updated_at: str
    overall_status: str
    summary: str
    case_count: int
    passed_case_count: int
    failed_case_count: int
    cases: list[OfficeFlowCaseResult]
    report_path: str
    artifact_root: str


class _RegressionGoogleWorkspaceManager:
    def __init__(self) -> None:
        self.connector_statuses = {
            "gmail": "ready",
            "google_drive": "ready",
            "google_calendar": "ready",
        }
        self.connector_details = {
            "gmail": "Gmail connector credentials and token are present.",
            "google_drive": "Google Drive connector credentials and token are present.",
            "google_calendar": "Google Calendar connector credentials and token are present.",
        }
        self.gmail_messages = [
            {"id": "msg-1", "threadId": "thread-1"},
            {"id": "msg-2", "threadId": "thread-2"},
        ]
        self.gmail_message_payloads = {
            "msg-1": {
                "id": "msg-1",
                "threadId": "thread-1",
                "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                "snippet": "Can you send the revised proposal and confirm the planning sync today?",
                "internalDate": "1776160800000",
                "payload": {
                    "headers": [
                        {"name": "Subject", "value": "Revised proposal"},
                        {"name": "From", "value": "Client Team <client@example.com>"},
                        {"name": "To", "value": "Me <me@example.com>"},
                        {"name": "Date", "value": "Wed, 15 Apr 2026 08:00:00 +0700"},
                    ],
                    "parts": [{"filename": "proposal-v2.pdf"}],
                },
            },
            "msg-2": {
                "id": "msg-2",
                "threadId": "thread-2",
                "labelIds": ["INBOX"],
                "snippet": "Agenda notes for planning sync",
                "internalDate": "1776157200000",
                "payload": {
                    "headers": [
                        {"name": "Subject", "value": "Planning Sync roadmap"},
                        {"name": "From", "value": "PM <pm@example.com>"},
                        {"name": "To", "value": "Me <me@example.com>"},
                        {"name": "Date", "value": "Wed, 15 Apr 2026 07:00:00 +0700"},
                    ],
                },
            },
        }
        self.drive_files = [
            {
                "id": "file-1",
                "name": "Planning Sync Deck",
                "mimeType": "application/vnd.google-apps.presentation",
                "modifiedTime": "2026-04-15T06:00:00Z",
                "webViewLink": "https://drive.google.com/file-1",
            },
            {
                "id": "file-2",
                "name": "Proposal Summary",
                "mimeType": "application/pdf",
                "modifiedTime": "2026-04-15T05:00:00Z",
                "webViewLink": "https://drive.google.com/file-2",
            },
        ]
        self.calendar_events = [
            {
                "id": "event-1",
                "summary": "Planning Sync",
                "status": "confirmed",
                "description": "Review roadmap, milestones, and proposal follow-up.",
                "organizer": {"email": "pm@example.com"},
                "attendees": [{"email": "pm@example.com"}, {"email": "eng@example.com"}],
                "start": {"dateTime": "2026-04-15T14:00:00+07:00"},
                "end": {"dateTime": "2026-04-15T15:00:00+07:00"},
                "htmlLink": "https://calendar.google.com/event-1",
                "conferenceData": {"entryPoints": [{"uri": "https://meet.google.com/plan-sync"}]},
            }
        ]
        self.sent_messages: list[dict[str, Any]] = []
        self.created_events: list[dict[str, Any]] = []

    def snapshot(self) -> dict[str, Any]:
        items = []
        for name in ("google_drive", "gmail", "google_calendar"):
            items.append(
                {
                    "name": name,
                    "label": {
                        "google_drive": "Google Drive",
                        "gmail": "Gmail",
                        "google_calendar": "Google Calendar",
                    }.get(name, name),
                    "status": self.connector_statuses.get(name, "disabled"),
                    "detail": self.connector_details.get(name, ""),
                }
            )
        return {
            "updated_at": "2026-04-15T00:00:00Z",
            "overall_status": "ready",
            "connector_count": len(items),
            "ready_count": len(items),
            "enabled_count": len(items),
            "items": items,
            "issues": [],
        }

    def status(self, name: str) -> Any:
        return SimpleNamespace(
            name=name,
            label={
                "google_drive": "Google Drive",
                "gmail": "Gmail",
                "google_calendar": "Google Calendar",
            }.get(name, name),
            status=self.connector_statuses.get(name, "disabled"),
            detail=self.connector_details.get(name, ""),
        )

    def gmail_list_messages(self, *, query: str = "", max_results: int = 10, timeout_seconds: int = 20) -> dict[str, Any]:
        del query, timeout_seconds
        return {
            "messages": list(self.gmail_messages)[:max_results],
            "result_size_estimate": len(self.gmail_messages),
            "next_page_token": None,
        }

    def gmail_get_message(self, message_id: str, *, format: str = "metadata", timeout_seconds: int = 20) -> dict[str, Any]:
        del format, timeout_seconds
        return dict(self.gmail_message_payloads[message_id])

    def gmail_send_message(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        thread_id: str | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        del cc, bcc, timeout_seconds
        payload = {
            "id": f"sent-{len(self.sent_messages) + 1}",
            "thread_id": str(thread_id or f"thread-{len(self.sent_messages) + 1}"),
            "label_ids": ["SENT"],
            "to": to,
            "subject": subject,
            "body_text": body_text,
        }
        self.sent_messages.append(payload)
        return dict(payload)

    def drive_list_files(self, *, query: str = "", page_size: int = 10, timeout_seconds: int = 20) -> dict[str, Any]:
        del query, timeout_seconds
        return {
            "files": list(self.drive_files)[:page_size],
            "next_page_token": None,
        }

    def calendar_list_events(
        self,
        *,
        calendar_id: str = "primary",
        time_min: str | None = None,
        time_max: str | None = None,
        max_results: int = 10,
        query: str = "",
        single_events: bool = True,
        order_by: str = "startTime",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        del time_min, time_max, query, single_events, order_by, timeout_seconds
        return {
            "calendar_id": calendar_id,
            "events": list(self.calendar_events)[:max_results],
            "next_page_token": None,
        }

    def calendar_get_event(self, event_id: str, *, calendar_id: str = "primary", timeout_seconds: int = 20) -> dict[str, Any]:
        del calendar_id, timeout_seconds
        for item in self.calendar_events:
            if str(dict(item).get("id") or "") == str(event_id):
                return dict(item)
        raise KeyError(event_id)

    def calendar_create_event(
        self,
        *,
        calendar_id: str = "primary",
        summary: str,
        start: str,
        end: str,
        description: str = "",
        location: str = "",
        attendees: list[str] | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        del timeout_seconds
        payload = {
            "id": f"created-event-{len(self.created_events) + 1}",
            "summary": summary,
            "status": "confirmed",
            "description": description,
            "location": location,
            "attendees": [{"email": item} for item in list(attendees or [])],
            "start": {"dateTime": start},
            "end": {"dateTime": end},
            "htmlLink": f"https://calendar.google.com/{calendar_id}/created-event-{len(self.created_events) + 1}",
        }
        self.created_events.append(payload)
        return dict(payload)


class OfficeFlowRegressionRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_office_flow_regression.json"

    def run(self) -> dict[str, Any]:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"_{uuid.uuid4().hex[:8]}"
        artifact_root = self.outputs_dir / "office_flow_regression" / run_id
        module_state_dir = artifact_root / "state"
        module_outputs_dir = artifact_root / "outputs"
        module_state_dir.mkdir(parents=True, exist_ok=True)
        module_outputs_dir.mkdir(parents=True, exist_ok=True)
        manager = _RegressionGoogleWorkspaceManager()
        module = OfficeAssistantModule(
            state_dir=module_state_dir,
            outputs_dir=module_outputs_dir,
            google_workspace_manager=manager,
        )
        scope = {
            "session_id": "telegram:42",
            "channel_id": "telegram",
            "provider": "telegram",
            "user_id": "42",
        }
        draft_reply = module.draft_reply(
            message_id="msg-1",
            instruction="I will send the revised proposal by end of day.",
            tone="professional",
            context_scope=scope,
        )
        send_preview = module.send_email(
            recipient=str(dict(draft_reply.get("draft") or {}).get("recipient") or ""),
            subject=str(dict(draft_reply.get("draft") or {}).get("subject") or ""),
            body_text=str(dict(draft_reply.get("draft") or {}).get("body_text") or ""),
            thread_id=str(dict(draft_reply.get("draft") or {}).get("thread_id") or ""),
            confirmed=False,
            context_scope=scope,
            evidence_artifacts=list(draft_reply.get("artifacts") or []),
        )
        confirm_send = module.send_email(
            recipient=str(dict(draft_reply.get("draft") or {}).get("recipient") or ""),
            subject=str(dict(draft_reply.get("draft") or {}).get("subject") or ""),
            body_text=str(dict(draft_reply.get("draft") or {}).get("body_text") or ""),
            thread_id=str(dict(draft_reply.get("draft") or {}).get("thread_id") or ""),
            confirmed=True,
            context_scope=scope,
            evidence_artifacts=list(draft_reply.get("artifacts") or []),
        )
        email_stats = module.email_stats_today(context_scope=scope)
        drive_summary = module.drive_summary(context_scope=scope)
        calendar_agenda = module.calendar_agenda(context_scope=scope)
        calendar_event_preview = module.create_calendar_event(
            summary="Renewal Follow-up",
            start="2026-04-16T10:00:00+07:00",
            end="2026-04-16T10:30:00+07:00",
            description="Confirm next steps from planning sync.",
            attendees=["client@example.com"],
            confirmed=False,
            context_scope=scope,
        )
        calendar_event_confirm = module.create_calendar_event(
            summary="Renewal Follow-up",
            start="2026-04-16T10:00:00+07:00",
            end="2026-04-16T10:30:00+07:00",
            description="Confirm next steps from planning sync.",
            attendees=["client@example.com"],
            confirmed=True,
            context_scope=scope,
            evidence_artifacts=list(calendar_event_preview.get("artifacts") or []),
        )
        reminder_preview = module.create_reminder(
            title="Send revised proposal",
            due_at="2026-04-16T17:00:00+07:00",
            priority="high",
            confirmed=False,
            context_scope=scope,
        )
        reminder_confirm = module.create_reminder(
            title="Send revised proposal",
            due_at="2026-04-16T17:00:00+07:00",
            priority="high",
            confirmed=True,
            context_scope=scope,
            evidence_artifacts=list(reminder_preview.get("artifacts") or []),
        )
        meeting_notes = module.meeting_notes_summary(
            title="Planning Sync",
            transcript=(
                "Decision: renew the client plan for one quarter. "
                "Action: Alice sends the revised proposal by Friday. "
                "Risk: legal review may delay signature."
            ),
            context_scope=scope,
        )
        document_draft = module.compose_document(
            title="Renewal Proposal",
            brief="Propose renewing the client plan for one quarter and list the next steps from planning sync.",
            document_type="proposal",
            audience="client sponsor",
            tone="professional",
            context_scope=scope,
            evidence_artifacts=list(meeting_notes.get("artifacts") or []),
        )
        meeting_prep = module.meeting_prep(event_id="event-1", context_scope=scope)
        cases = [
            self._evaluate_case(
                "draft_reply",
                "draft_reply",
                draft_reply,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "draft_reply did not complete"),
                    self._require(bool(dict(payload.get("draft") or {}).get("recipient")), "draft_reply missing recipient"),
                    self._require(Path(str(payload.get("audit_record_path") or "")).exists(), "draft_reply audit record missing"),
                ),
            ),
            self._evaluate_case(
                "send_preview",
                "send_email",
                send_preview,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "needs_confirmation", "send preview did not pause for confirmation"),
                    self._require(bool(payload.get("confirmation_required")), "send preview must require confirmation"),
                    self._require(int(dict(payload.get("context_pack") or {}).get("artifact_count") or 0) >= 2, "send preview lost evidence artifacts"),
                ),
            ),
            self._evaluate_case(
                "confirm_send",
                "send_email",
                confirm_send,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "confirmed send did not complete"),
                    self._require(str(payload.get("message_id") or "").startswith("sent-"), "confirmed send missing provider message id"),
                    self._require(bool(payload.get("confirmed")), "confirmed send did not retain confirmation state"),
                ),
            ),
            self._evaluate_case(
                "email_stats_today",
                "email_stats_today",
                email_stats,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "email_stats_today did not complete"),
                    self._require(int(payload.get("message_count") or 0) >= 2, "email_stats_today missing message count"),
                    self._require(int(dict(payload.get("stats") or {}).get("unread_count") or 0) >= 1, "email_stats_today unread count regression"),
                ),
            ),
            self._evaluate_case(
                "drive_report_summary",
                "drive_summary",
                drive_summary,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "drive_summary did not complete"),
                    self._require(int(payload.get("file_count") or 0) >= 1, "drive_summary missing files"),
                ),
            ),
            self._evaluate_case(
                "calendar_agenda",
                "calendar_agenda",
                calendar_agenda,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "calendar_agenda did not complete"),
                    self._require(int(payload.get("event_count") or 0) >= 1, "calendar_agenda missing events"),
                ),
            ),
            self._evaluate_case(
                "create_calendar_event_preview",
                "create_calendar_event",
                calendar_event_preview,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "needs_confirmation", "calendar event preview did not pause for confirmation"),
                    self._require(bool(payload.get("confirmation_required")), "calendar event preview must require confirmation"),
                    self._require(int(dict(payload.get("context_pack") or {}).get("artifact_count") or 0) >= 1, "calendar event preview lost artifact evidence"),
                ),
            ),
            self._evaluate_case(
                "create_calendar_event_confirm",
                "create_calendar_event",
                calendar_event_confirm,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "calendar event confirm did not complete"),
                    self._require(str(payload.get("event_id") or "").startswith("created-event-"), "calendar event confirm missing provider event id"),
                    self._require(bool(payload.get("confirmed")), "calendar event confirm did not retain confirmation state"),
                ),
            ),
            self._evaluate_case(
                "create_reminder_preview",
                "create_reminder",
                reminder_preview,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "needs_confirmation", "reminder preview did not pause for confirmation"),
                    self._require(bool(payload.get("confirmation_required")), "reminder preview must require confirmation"),
                    self._require(int(dict(payload.get("context_pack") or {}).get("artifact_count") or 0) >= 1, "reminder preview lost artifact evidence"),
                ),
            ),
            self._evaluate_case(
                "create_reminder_confirm",
                "create_reminder",
                reminder_confirm,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "reminder confirm did not complete"),
                    self._require(str(payload.get("reminder_id") or "").startswith("reminder-"), "reminder confirm missing reminder id"),
                    self._require(bool(payload.get("confirmed")), "reminder confirm did not retain confirmation state"),
                ),
            ),
            self._evaluate_case(
                "meeting_notes_summary",
                "meeting_notes_summary",
                meeting_notes,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "meeting_notes_summary did not complete"),
                    self._require(len(list(payload.get("action_items") or [])) >= 1, "meeting_notes_summary missing action items"),
                    self._require(int(dict(payload.get("context_pack") or {}).get("artifact_count") or 0) >= 1, "meeting_notes_summary lost artifact evidence"),
                ),
            ),
            self._evaluate_case(
                "compose_document",
                "compose_document",
                document_draft,
                lambda payload: (
                    self._require(str(payload.get("status") or "") == "completed", "compose_document did not complete"),
                    self._require(str(payload.get("document_type") or "") == "proposal", "compose_document lost document type"),
                    self._require(int(dict(payload.get("context_pack") or {}).get("artifact_count") or 0) >= 2, "compose_document lost evidence artifacts"),
                ),
            ),
            self._evaluate_case(
                "meeting_prep",
                "meeting_prep",
                meeting_prep,
                lambda payload: (
                    self._require(bool(payload.get("meeting_found")), "meeting_prep did not resolve the meeting"),
                    self._require(len(list(payload.get("checklist") or [])) >= 3, "meeting_prep checklist is too short"),
                ),
            ),
            self._evaluate_case(
                "context_evidence_propagation",
                "send_email",
                confirm_send,
                self._validate_context_evidence_propagation,
            ),
        ]
        passed_case_count = sum(1 for item in cases if item.status == "pass")
        failed_case_count = len(cases) - passed_case_count
        overall_status = "pass" if failed_case_count == 0 else "degraded"
        summary = f"Office flow regression: {passed_case_count}/{len(cases)} cases passed."
        report_path = self._write_report(
            overall_status=overall_status,
            summary=summary,
            cases=cases,
            artifact_root=artifact_root,
        )
        payload = asdict(
            OfficeFlowRegressionResult(
                updated_at=datetime.now(timezone.utc).isoformat(),
                overall_status=overall_status,
                summary=summary,
                case_count=len(cases),
                passed_case_count=passed_case_count,
                failed_case_count=failed_case_count,
                cases=cases,
                report_path=report_path,
                artifact_root=str(artifact_root),
            )
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "summary": "Office flow regression has not been run yet.",
                "case_count": 0,
                "passed_case_count": 0,
                "failed_case_count": 0,
                "cases": [],
                "report_path": None,
                "artifact_root": None,
                "path": str(self.path),
            }
        payload = self._read_json(self.path) or {}
        payload["path"] = str(self.path)
        return payload

    def _evaluate_case(
        self,
        case_id: str,
        workflow: str,
        payload: dict[str, Any],
        validator,
    ) -> OfficeFlowCaseResult:
        try:
            validator(payload)
        except AssertionError as exc:
            return OfficeFlowCaseResult(
                case_id=case_id,
                workflow=workflow,
                status="fail",
                detail=str(exc).strip() or f"{case_id} failed.",
                audit_record_path=str(payload.get("audit_record_path") or "").strip() or None,
            )
        return OfficeFlowCaseResult(
            case_id=case_id,
            workflow=workflow,
            status="pass",
            detail=f"{case_id} passed.",
            audit_record_path=str(payload.get("audit_record_path") or "").strip() or None,
        )

    def _validate_context_evidence_propagation(self, payload: dict[str, Any]) -> None:
        context_pack = dict(payload.get("context_pack") or {})
        counts_by_source = dict(context_pack.get("counts_by_source") or {})
        self._require(int(context_pack.get("artifact_count") or 0) >= 2, "context_pack lost evidence artifacts")
        self._require(int(counts_by_source.get("gmail") or 0) >= 1, "gmail evidence did not propagate")
        self._require(int(counts_by_source.get("office_assistant") or 0) >= 1, "draft evidence did not propagate")
        audit_path = Path(str(payload.get("audit_record_path") or ""))
        self._require(audit_path.exists(), "audit record missing for evidence propagation case")
        audit_payload = self._read_json(audit_path) or {}
        evidence = dict(audit_payload.get("evidence") or {})
        scope = dict(audit_payload.get("scope") or {})
        self._require(int(evidence.get("artifact_count") or 0) >= 2, "audit evidence summary regressed")
        self._require(str(scope.get("session_id") or "") == "telegram:42", "audit scope lost session_id")

    @staticmethod
    def _require(condition: bool, detail: str) -> None:
        if not condition:
            raise AssertionError(detail)

    def _write_report(
        self,
        *,
        overall_status: str,
        summary: str,
        cases: list[OfficeFlowCaseResult],
        artifact_root: Path,
    ) -> str:
        path = self.outputs_dir / f"office_flow_regression_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Office Flow Regression",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Summary: {summary}",
            f"- Artifact root: `{artifact_root}`",
            "",
            "## Cases",
            "",
        ]
        for item in cases:
            lines.extend(
                [
                    f"### {item.case_id}",
                    "",
                    f"- Workflow: `{item.workflow}`",
                    f"- Status: `{item.status}`",
                    f"- Detail: {item.detail}",
                    f"- Audit record: `{item.audit_record_path or 'n/a'}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}
