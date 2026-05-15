import json
import shutil
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace

from ecosystem.config import get_settings
from ecosystem.domains.office import OfficeAssistantModule


class _FakeGoogleWorkspaceManager:
    def __init__(
        self,
        *,
        connector_statuses: dict[str, str] | None = None,
        connector_details: dict[str, str] | None = None,
        gmail_messages: list[dict] | None = None,
        gmail_message_payloads: dict[str, dict] | None = None,
        drive_files: list[dict] | None = None,
        calendar_events: list[dict] | None = None,
    ) -> None:
        self.connector_statuses = connector_statuses or {
            "gmail": "ready",
            "google_drive": "ready",
            "google_calendar": "ready",
        }
        self.connector_details = connector_details or {
            "gmail": "Gmail connector credentials and token are present.",
            "google_drive": "Google Drive connector credentials and token are present.",
            "google_calendar": "Google Calendar connector credentials and token are present.",
        }
        self.gmail_messages = gmail_messages or []
        self.gmail_message_payloads = gmail_message_payloads or {}
        self.drive_files = drive_files or []
        self.calendar_events = calendar_events or []
        self.sent_messages: list[dict] = []
        self.created_events: list[dict] = []
        self.created_drive_files: list[dict] = []

    def snapshot(self) -> dict:
        items = []
        for name in ("google_drive", "gmail", "google_calendar"):
            status = self.connector_statuses.get(name, "disabled")
            items.append(
                {
                    "name": name,
                    "label": {
                        "google_drive": "Google Drive",
                        "gmail": "Gmail",
                        "google_calendar": "Google Calendar",
                    }.get(name, name),
                    "status": status,
                    "detail": self.connector_details.get(name, ""),
                }
            )
        ready_count = sum(1 for item in items if item["status"] == "ready")
        return {
            "updated_at": "2026-04-14T00:00:00Z",
            "overall_status": "ready" if ready_count == len(items) else "partial",
            "connector_count": len(items),
            "ready_count": ready_count,
            "enabled_count": ready_count,
            "items": items,
            "issues": [],
        }

    def status(self, name: str):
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

    def gmail_list_messages(self, *, query: str = "", max_results: int = 10, timeout_seconds: int = 20) -> dict:
        del query, timeout_seconds
        return {
            "messages": list(self.gmail_messages)[:max_results],
            "result_size_estimate": len(self.gmail_messages),
            "next_page_token": None,
        }

    def gmail_get_message(self, message_id: str, *, format: str = "metadata", timeout_seconds: int = 20) -> dict:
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
    ) -> dict:
        del cc, bcc, thread_id, timeout_seconds
        payload = {
            "id": f"sent-{len(self.sent_messages) + 1}",
            "thread_id": f"thread-{len(self.sent_messages) + 1}",
            "label_ids": ["SENT"],
            "to": to,
            "subject": subject,
            "body_text": body_text,
        }
        self.sent_messages.append(payload)
        return dict(payload)

    def drive_list_files(self, *, query: str = "", page_size: int = 10, timeout_seconds: int = 20) -> dict:
        del query, timeout_seconds
        return {
            "files": list(self.drive_files)[:page_size],
            "next_page_token": None,
        }

    def drive_create_text_file(
        self,
        *,
        name: str,
        content: str,
        parent_id: str = "",
        mime_type: str = "text/markdown",
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        payload = {
            "id": f"drive-created-{len(self.created_drive_files) + 1}",
            "name": name,
            "mimeType": mime_type,
            "modifiedTime": "2026-04-23T00:00:00Z",
            "webViewLink": f"https://drive.google.com/{len(self.created_drive_files) + 1}",
            "parents": [parent_id] if parent_id else [],
            "size": len(content.encode("utf-8")),
        }
        self.created_drive_files.append(
            {"name": name, "content": content, "parent_id": parent_id, "mime_type": mime_type}
        )
        return payload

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
    ) -> dict:
        del time_min, time_max, query, single_events, order_by, timeout_seconds
        return {
            "calendar_id": calendar_id,
            "events": list(self.calendar_events)[:max_results],
            "next_page_token": None,
        }

    def calendar_get_event(self, event_id: str, *, calendar_id: str = "primary", timeout_seconds: int = 20) -> dict:
        del calendar_id, timeout_seconds
        for item in self.calendar_events:
            if str(dict(item).get("id") or "") == str(event_id):
                return dict(item)
        raise KeyError(event_id)

    def calendar_create_event(self, **kwargs) -> dict:
        self.created_events.append(dict(kwargs))
        attendees = [{"email": email} for email in list(kwargs.get("attendees") or [])]
        event_id = f"created-{len(self.created_events)}"
        return {
            "id": event_id,
            "summary": kwargs.get("summary") or "",
            "status": "confirmed",
            "description": kwargs.get("description") or "",
            "location": kwargs.get("location") or "",
            "attendees": attendees,
            "start": {"dateTime": kwargs.get("start") or ""},
            "end": {"dateTime": kwargs.get("end") or ""},
            "htmlLink": f"https://calendar.google.com/{event_id}",
        }


class OfficeAssistantModuleTests(unittest.TestCase):
    def _make_state_dir(self, suffix: str) -> tuple:
        settings = get_settings()
        root = settings.tmp_dir / f"office_assistant_{suffix}_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        return root, state_dir, outputs_dir

    @staticmethod
    def _read_json(path: str | Path) -> dict:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def test_snapshot_reports_partial_when_only_gmail_is_ready(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("snapshot")
        try:
            manager = _FakeGoogleWorkspaceManager(
                connector_statuses={"gmail": "ready", "google_drive": "disabled", "google_calendar": "disabled"},
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.snapshot()

            self.assertEqual(payload["status"], "partial")
            self.assertTrue(payload["available"])
            self.assertIn("calendar=disabled", payload["detail"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_email_triage_normalizes_messages_and_writes_audit_record(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("triage")
        try:
            manager = _FakeGoogleWorkspaceManager(
                gmail_messages=[
                    {"id": "msg-1", "threadId": "thread-1"},
                    {"id": "msg-2", "threadId": "thread-2"},
                ],
                gmail_message_payloads={
                    "msg-1": {
                        "id": "msg-1",
                        "threadId": "thread-1",
                        "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                        "snippet": "Need follow up before deadline",
                        "internalDate": "1713052800000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Action required: Budget review"},
                                {"name": "From", "value": "Boss <boss@example.com>"},
                                {"name": "To", "value": "Me <me@example.com>"},
                                {"name": "Date", "value": "Mon, 14 Apr 2026 08:00:00 +0000"},
                            ],
                            "parts": [{"filename": "budget.xlsx"}],
                        },
                    },
                    "msg-2": {
                        "id": "msg-2",
                        "threadId": "thread-2",
                        "labelIds": ["INBOX"],
                        "snippet": "Weekly team notes",
                        "internalDate": "1712966400000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Weekly notes"},
                                {"name": "From", "value": "Team <team@example.com>"},
                            ],
                        },
                    },
                },
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.email_triage(
                max_results=2,
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["message_count"], 2)
            self.assertGreaterEqual(payload["attention_count"], 1)
            self.assertTrue(payload["items"][0]["has_attachments"])
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "gmail_message")
            self.assertEqual(payload["context_pack"]["artifact_count"], 2)
            self.assertEqual(payload["context_pack"]["counts_by_source"]["gmail"], 2)
            self.assertEqual(payload["context_pack"]["scope"]["session_id"], "telegram:42")
            self.assertTrue(Path(payload["audit_record_path"]).exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_drive_summary_groups_categories(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("drive")
        try:
            manager = _FakeGoogleWorkspaceManager(
                drive_files=[
                    {
                        "id": "file-1",
                        "name": "Meeting Notes",
                        "mimeType": "application/vnd.google-apps.document",
                        "modifiedTime": "2026-04-14T06:00:00Z",
                        "webViewLink": "https://drive.google.com/file-1",
                    },
                    {
                        "id": "file-2",
                        "name": "Q2 Folder",
                        "mimeType": "application/vnd.google-apps.folder",
                        "modifiedTime": "2026-04-13T06:00:00Z",
                        "webViewLink": "https://drive.google.com/file-2",
                    },
                ],
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.drive_summary(page_size=5)

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["file_count"], 2)
            self.assertEqual(payload["categories"]["document"], 1)
            self.assertEqual(payload["categories"]["folder"], 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_calendar_agenda_summarizes_events(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("calendar")
        try:
            manager = _FakeGoogleWorkspaceManager(
                calendar_events=[
                    {
                        "id": "event-1",
                        "summary": "Daily Standup",
                        "status": "confirmed",
                        "start": {"dateTime": "2026-04-15T09:00:00+07:00"},
                        "end": {"dateTime": "2026-04-15T09:30:00+07:00"},
                        "location": "Meet",
                        "htmlLink": "https://calendar.google.com/event-1",
                        "conferenceData": {"entryPoints": [{"uri": "https://meet.google.com/abc-defg-hij"}]},
                    }
                ],
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.calendar_agenda(days_ahead=2, max_results=5)

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["event_count"], 1)
            self.assertEqual(payload["items"][0]["summary"], "Daily Standup")
            self.assertEqual(payload["highlights"][0]["meeting_link"], "https://meet.google.com/abc-defg-hij")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_compose_document_can_write_report_to_drive(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("compose_drive")
        try:
            manager = _FakeGoogleWorkspaceManager()
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.compose_document(
                title="Facebook Group Report",
                brief="Summarize the group findings and next steps.",
                write_to_drive=True,
                drive_parent_id="folder-123",
                drive_file_name="facebook-group-report.md",
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["drive_write_status"], "completed")
            self.assertEqual(payload["drive_file"]["name"], "facebook-group-report.md")
            self.assertEqual(manager.created_drive_files[0]["parent_id"], "folder-123")
            self.assertTrue(any(item.get("artifact_type") == "drive_file" for item in payload["artifacts"]))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_create_calendar_event_requires_confirmation_before_creating(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("calendar_event_pending")
        try:
            manager = _FakeGoogleWorkspaceManager()
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.create_calendar_event(
                summary="Client Review",
                start="2026-04-17T10:00:00+07:00",
                end="2026-04-17T11:00:00+07:00",
                location="Google Meet",
                attendees=["client@example.com"],
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
                confirmed=False,
            )

            self.assertEqual(payload["status"], "needs_confirmation")
            self.assertTrue(payload["confirmation_required"])
            self.assertEqual(payload["summary"], "Client Review")
            self.assertEqual(payload["attendees"], ["client@example.com"])
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "calendar_event_draft")
            self.assertEqual(payload["context_pack"]["artifact_count"], 1)
            self.assertEqual(len(manager.created_events), 0)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["confirmation"]["state"], "pending")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_create_calendar_event_creates_when_confirmed(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("calendar_event_confirmed")
        try:
            manager = _FakeGoogleWorkspaceManager()
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.create_calendar_event(
                summary="Client Review",
                start="2026-04-17T10:00:00+07:00",
                end="2026-04-17T11:00:00+07:00",
                description="Review renewal plan.",
                location="Google Meet",
                attendees=["client@example.com"],
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
                confirmed=True,
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["event_id"], "created-1")
            self.assertEqual(payload["summary"], "Client Review")
            self.assertEqual(payload["html_link"], "https://calendar.google.com/created-1")
            self.assertEqual(manager.created_events[0]["summary"], "Client Review")
            self.assertEqual(payload["context_pack"]["artifact_count"], 2)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["confirmation"]["state"], "confirmed")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_create_reminder_requires_confirmation_before_saving(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("reminder_pending")
        try:
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=_FakeGoogleWorkspaceManager(),
            )

            payload = module.create_reminder(
                title="Send renewal proposal",
                due_at="2026-04-18T09:00:00+07:00",
                priority="high",
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
                confirmed=False,
            )

            self.assertEqual(payload["status"], "needs_confirmation")
            self.assertEqual(payload["title"], "Send renewal proposal")
            self.assertEqual(payload["priority"], "high")
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "office_reminder")
            self.assertEqual(module.list_reminders()["reminder_count"], 0)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["confirmation"]["state"], "pending")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_create_reminder_saves_when_confirmed_and_daily_brief_surfaces_it(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("reminder_confirmed")
        try:
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=_FakeGoogleWorkspaceManager(),
            )

            payload = module.create_reminder(
                title="Send renewal proposal",
                due_at="2026-04-18T09:00:00+07:00",
                priority="high",
                confirmed=True,
            )
            reminders = module.list_reminders()
            brief = module.daily_brief()

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(reminders["reminder_count"], 1)
            self.assertEqual(reminders["items"][0]["title"], "Send renewal proposal")
            self.assertEqual(len(brief["focus_items"]["reminders"]), 1)
            self.assertEqual(brief["context_pack"]["counts_by_type"]["office_reminder"], 1)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["confirmation"]["state"], "confirmed")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_meeting_notes_summary_extracts_decisions_actions_and_risks(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("meeting_notes")
        try:
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=_FakeGoogleWorkspaceManager(),
            )

            payload = module.meeting_notes_summary(
                title="Renewal Sync",
                transcript=(
                    "Decision: renew the client plan for one quarter. "
                    "Action: Alice to send the proposal by Friday. "
                    "Risk: legal review may delay signature. "
                    "Bob will prepare pricing options."
                ),
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["title"], "Renewal Sync")
            self.assertIn("renew the client plan", payload["summary"])
            self.assertEqual(len(payload["decisions"]), 1)
            self.assertEqual(len(payload["action_items"]), 1)
            self.assertEqual(len(payload["risks"]), 1)
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "meeting_notes_summary")
            self.assertEqual(payload["context_pack"]["counts_by_type"]["meeting_notes_summary"], 1)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["workflow"], "meeting_notes_summary")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_compose_document_creates_draft_artifact_and_audit(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("compose_document")
        try:
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=_FakeGoogleWorkspaceManager(),
            )

            payload = module.compose_document(
                title="Renewal Proposal",
                brief="Propose renewing the client plan for one quarter and list the next steps.",
                document_type="proposal",
                audience="client sponsor",
                tone="professional",
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["document_type"], "proposal")
            self.assertIn("Renewal Proposal", payload["body_text"])
            self.assertGreater(payload["word_count"], 10)
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "office_document_draft")
            self.assertEqual(payload["context_pack"]["counts_by_type"]["office_document_draft"], 1)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["workflow"], "compose_document")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_meeting_prep_combines_calendar_email_and_drive(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("meeting_prep")
        try:
            manager = _FakeGoogleWorkspaceManager(
                gmail_messages=[{"id": "msg-1", "threadId": "thread-1"}],
                gmail_message_payloads={
                    "msg-1": {
                        "id": "msg-1",
                        "threadId": "thread-1",
                        "labelIds": ["INBOX", "UNREAD"],
                        "snippet": "Please review the roadmap before the planning sync",
                        "internalDate": "1713052800000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Planning Sync roadmap"},
                                {"name": "From", "value": "PM <pm@example.com>"},
                            ],
                        },
                    }
                },
                drive_files=[
                    {
                        "id": "file-1",
                        "name": "Planning Sync Deck",
                        "mimeType": "application/vnd.google-apps.presentation",
                        "modifiedTime": "2026-04-15T06:00:00Z",
                        "webViewLink": "https://drive.google.com/file-1",
                    }
                ],
                calendar_events=[
                    {
                        "id": "event-1",
                        "summary": "Planning Sync",
                        "status": "confirmed",
                        "description": "Review roadmap and milestones",
                        "organizer": {"email": "pm@example.com"},
                        "attendees": [{"email": "pm@example.com"}, {"email": "eng@example.com"}],
                        "start": {"dateTime": "2026-04-15T14:00:00+07:00"},
                        "end": {"dateTime": "2026-04-15T15:00:00+07:00"},
                        "htmlLink": "https://calendar.google.com/event-1",
                        "conferenceData": {"entryPoints": [{"uri": "https://meet.google.com/plan-sync"}]},
                    }
                ],
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.meeting_prep(event_id="event-1")

            self.assertEqual(payload["status"], "completed")
            self.assertTrue(payload["meeting_found"])
            self.assertEqual(payload["meeting_event"]["summary"], "Planning Sync")
            self.assertEqual(payload["email_triage"]["message_count"], 1)
            self.assertEqual(payload["drive_summary"]["file_count"], 1)
            self.assertGreaterEqual(len(payload["checklist"]), 3)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_send_test_email_uses_gmail_connector_and_writes_audit_record(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("send_test_email")
        try:
            manager = _FakeGoogleWorkspaceManager()
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.send_test_email(
                recipient="a3ddesign84@gmail.com",
                subject="Office send test",
                body_text="This is a test email from JARVIS.",
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["recipient"], "a3ddesign84@gmail.com")
            self.assertEqual(payload["message_id"], "sent-1")
            self.assertTrue(Path(payload["audit_record_path"]).exists())
            self.assertEqual(manager.sent_messages[0]["to"], "a3ddesign84@gmail.com")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_draft_reply_builds_reply_from_source_message(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("draft_reply")
        try:
            manager = _FakeGoogleWorkspaceManager(
                gmail_message_payloads={
                    "msg-1": {
                        "id": "msg-1",
                        "threadId": "thread-1",
                        "labelIds": ["INBOX", "UNREAD"],
                        "snippet": "Can you send the revised proposal today?",
                        "internalDate": "1713052800000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Revised proposal"},
                                {"name": "From", "value": "Client Team <client@example.com>"},
                            ],
                        },
                    }
                },
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.draft_reply(
                message_id="msg-1",
                instruction="I will send the revised proposal by end of day.",
                tone="professional",
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["draft"]["recipient"], "client@example.com")
            self.assertEqual(payload["draft"]["subject"], "Re: Revised proposal")
            self.assertIn("I will send the revised proposal by end of day.", payload["draft"]["body_text"])
            self.assertEqual(payload["draft"]["thread_id"], "thread-1")
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "gmail_message")
            self.assertEqual(payload["context_pack"]["artifact_count"], 1)
            self.assertEqual(payload["context_pack"]["scope"]["session_id"], "telegram:42")
            self.assertEqual(payload["context_pack"]["citations"][0]["label"], "gmail:Revised proposal")
            self.assertTrue(Path(payload["audit_record_path"]).exists())
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["scope"]["session_id"], "telegram:42")
            self.assertEqual(record["evidence"]["artifact_count"], 1)
            self.assertEqual(record["risk_class"], "read_only")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_send_email_requires_confirmation_before_sending(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("send_email_pending")
        try:
            manager = _FakeGoogleWorkspaceManager()
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.send_email(
                recipient="client@example.com",
                subject="Follow-up",
                body_text="Here is the requested update.",
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
                confirmed=False,
            )

            self.assertEqual(payload["status"], "needs_confirmation")
            self.assertTrue(payload["confirmation_required"])
            self.assertEqual(payload["artifacts"][0]["artifact_type"], "email_draft")
            self.assertEqual(payload["context_pack"]["artifact_count"], 1)
            self.assertEqual(payload["context_pack"]["scope"]["session_id"], "telegram:42")
            self.assertEqual(len(manager.sent_messages), 0)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["confirmation"]["state"], "pending")
            self.assertFalse(record["confirmation"]["confirmed"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_send_email_sends_when_confirmed(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("send_email_confirmed")
        try:
            manager = _FakeGoogleWorkspaceManager()
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.send_email(
                recipient="client@example.com",
                subject="Follow-up",
                body_text="Here is the requested update.",
                cc=["ops@example.com"],
                thread_id="thread-9",
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
                confirmed=True,
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["recipient"], "client@example.com")
            self.assertEqual(payload["message_id"], "sent-1")
            self.assertEqual(payload["context_pack"]["artifact_count"], 1)
            self.assertEqual(payload["context_pack"]["scope"]["channel_id"], "telegram")
            self.assertEqual(manager.sent_messages[0]["subject"], "Follow-up")
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["confirmation"]["state"], "confirmed")
            self.assertTrue(record["confirmation"]["confirmed"])
            self.assertEqual(record["risk_class"], "external_write")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_send_email_propagates_evidence_artifacts_from_draft(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("send_email_evidence")
        try:
            manager = _FakeGoogleWorkspaceManager(
                gmail_message_payloads={
                    "msg-1": {
                        "id": "msg-1",
                        "threadId": "thread-1",
                        "labelIds": ["INBOX", "UNREAD"],
                        "snippet": "Can you send the revised proposal today?",
                        "internalDate": "1713052800000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Revised proposal"},
                                {"name": "From", "value": "Client Team <client@example.com>"},
                            ],
                        },
                    }
                },
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            draft_payload = module.draft_reply(
                message_id="msg-1",
                instruction="I will send the revised proposal by end of day.",
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
            )
            payload = module.send_email(
                recipient=draft_payload["draft"]["recipient"],
                subject=draft_payload["draft"]["subject"],
                body_text=draft_payload["draft"]["body_text"],
                thread_id=draft_payload["draft"]["thread_id"],
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                },
                evidence_artifacts=draft_payload["artifacts"],
                confirmed=True,
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["context_pack"]["artifact_count"], 2)
            self.assertEqual(payload["context_pack"]["counts_by_source"]["gmail"], 1)
            self.assertEqual(payload["context_pack"]["counts_by_source"]["office_assistant"], 1)
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["evidence"]["artifact_count"], 2)
            self.assertEqual(record["scope"]["session_id"], "telegram:42")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_email_stats_today_summarizes_counts_and_writes_audit_record(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("email_stats_today")
        try:
            manager = _FakeGoogleWorkspaceManager(
                gmail_messages=[{"id": "msg-1", "threadId": "thread-1"}, {"id": "msg-2", "threadId": "thread-2"}],
                gmail_message_payloads={
                    "msg-1": {
                        "id": "msg-1",
                        "threadId": "thread-1",
                        "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                        "snippet": "Need approval for the revised proposal",
                        "internalDate": "1713052800000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Revised proposal"},
                                {"name": "From", "value": "Client Team <client@example.com>"},
                            ],
                            "parts": [{"filename": "proposal.pdf"}],
                        },
                    },
                    "msg-2": {
                        "id": "msg-2",
                        "threadId": "thread-2",
                        "labelIds": ["INBOX"],
                        "snippet": "Planning sync notes",
                        "internalDate": "1713056400000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Planning Sync roadmap"},
                                {"name": "From", "value": "PM <pm@example.com>"},
                            ],
                        },
                    },
                },
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.email_stats_today(
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                }
            )

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["message_count"], 2)
            self.assertEqual(payload["stats"]["unread_count"], 1)
            self.assertEqual(payload["stats"]["important_count"], 1)
            self.assertEqual(payload["stats"]["attachment_count"], 1)
            self.assertTrue(Path(payload["audit_record_path"]).exists())
            record = self._read_json(payload["audit_record_path"])
            self.assertEqual(record["workflow"], "email_stats_today")
            self.assertEqual(record["evidence"]["artifact_count"], 2)
            self.assertEqual(record["scope"]["channel_id"], "telegram")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_daily_brief_combines_workflows_and_updates_state(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("brief")
        try:
            manager = _FakeGoogleWorkspaceManager(
                gmail_messages=[{"id": "msg-1", "threadId": "thread-1"}],
                gmail_message_payloads={
                    "msg-1": {
                        "id": "msg-1",
                        "threadId": "thread-1",
                        "labelIds": ["INBOX", "UNREAD"],
                        "snippet": "Please confirm the draft",
                        "internalDate": "1713052800000",
                        "payload": {
                            "headers": [
                                {"name": "Subject", "value": "Confirm draft"},
                                {"name": "From", "value": "Ops <ops@example.com>"},
                            ],
                        },
                    }
                },
                drive_files=[
                    {
                        "id": "file-1",
                        "name": "Draft Proposal",
                        "mimeType": "application/pdf",
                        "modifiedTime": "2026-04-14T06:00:00Z",
                        "webViewLink": "https://drive.google.com/file-1",
                    }
                ],
                calendar_events=[
                    {
                        "id": "event-1",
                        "summary": "Client Review",
                        "status": "confirmed",
                        "start": {"dateTime": "2026-04-15T14:00:00+07:00"},
                        "end": {"dateTime": "2026-04-15T15:00:00+07:00"},
                        "htmlLink": "https://calendar.google.com/event-1",
                    }
                ],
            )
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=manager,
            )

            payload = module.daily_brief(
                context_scope={
                    "session_id": "telegram:42",
                    "channel_id": "telegram",
                    "provider": "telegram",
                    "user_id": "42",
                }
            )
            state_payload = json.loads((state_dir / "office_assistant_state.json").read_text(encoding="utf-8"))

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(payload["calendar_status"], "completed")
            self.assertEqual(state_payload["last_workflow"], "daily_brief")
            self.assertEqual(len(payload["focus_items"]["emails"]), 1)
            self.assertEqual(len(payload["focus_items"]["drive_files"]), 1)
            self.assertEqual(len(payload["focus_items"]["calendar_events"]), 1)
            self.assertEqual(payload["context_pack"]["artifact_count"], 3)
            self.assertEqual(payload["context_pack"]["counts_by_source"]["gmail"], 1)
            self.assertEqual(payload["context_pack"]["counts_by_source"]["google_drive"], 1)
            self.assertEqual(payload["context_pack"]["counts_by_source"]["google_calendar"], 1)
            self.assertEqual(payload["context_pack"]["scope"]["channel_id"], "telegram")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_module_manifest_is_valid(self) -> None:
        root, state_dir, outputs_dir = self._make_state_dir("manifest")
        try:
            module = OfficeAssistantModule(
                state_dir=state_dir,
                outputs_dir=outputs_dir,
                google_workspace_manager=_FakeGoogleWorkspaceManager(),
            )

            manifest = module.module_manifest()

            self.assertEqual(manifest.validate(), [])
            self.assertEqual(manifest.module_name, "office_assistant")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
