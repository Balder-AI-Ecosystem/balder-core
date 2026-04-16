import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ecosystem.runtime.office_turns import try_handle_office_turn


class _FakeMemoryModule:
    def assess_grounding(self, kb, hits, *, primary_lane: str):
        del kb, hits
        return {"mode": primary_lane, "confidence": 1.0}

    def save_history_message(self, history, role: str, content: str, meta=None) -> None:
        history.saved.append({"role": role, "content": content, "meta": meta or {}})

    def knowledge_conflict_score(self, kb) -> float:
        del kb
        return 0.0


class _FakeOfficeModule:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def email_stats_today(self, **kwargs):
        self.calls.append(("email_stats_today", dict(kwargs)))
        return {
            "status": "completed",
            "message_count": 3,
            "stats": {
                "unread_count": 1,
                "important_count": 1,
                "attention_count": 2,
                "attachment_count": 1,
            },
            "top_senders": [{"sender": "Boss <boss@example.com>", "count": 2}],
            "items": [
                {
                    "id": "msg-1",
                    "thread_id": "thread-1",
                    "subject": "Budget approval",
                    "from": "Boss <boss@example.com>",
                    "date": "2026-04-16T08:00:00Z",
                    "snippet": "Need approval before noon.",
                    "category": "action",
                    "web_url": "https://mail.google.com/mail/u/0/#inbox/msg-1",
                }
            ],
            "context_pack": {
                "citations": [{"label": "gmail:Boss update", "url": "https://mail.google.com/mail/u/0/#inbox/msg-1"}],
            },
        }

    def email_triage(self, **kwargs):
        self.calls.append(("email_triage", dict(kwargs)))
        return {
            "status": "completed",
            "message_count": 2,
            "attention_count": 1,
            "items": [{"category": "action"}],
            "context_pack": {"citations": []},
        }

    def draft_reply(self, **kwargs):
        self.calls.append(("draft_reply", dict(kwargs)))
        return {
            "status": "completed",
            "message_id": kwargs.get("message_id") or "",
            "draft": {
                "recipient": "boss@example.com",
                "subject": "Re: Budget approval",
                "body_text": "Hi Boss,\nI will review and confirm before noon.",
                "thread_id": "thread-1",
            },
            "artifacts": [{"artifact_id": "gmail:draft:msg-1", "label": "Draft reply"}],
            "context_pack": {
                "citations": [{"label": "gmail:Budget approval", "url": "https://mail.google.com/mail/u/0/#inbox/msg-1"}],
            },
        }

    def create_calendar_event(self, **kwargs):
        self.calls.append(("create_calendar_event", dict(kwargs)))
        if kwargs.get("confirmed"):
            return {
                "status": "completed",
                "calendar_id": kwargs.get("calendar_id") or "primary",
                "event_id": "created-1",
                "summary": kwargs.get("summary") or "",
                "start": kwargs.get("start") or "",
                "end": kwargs.get("end") or "",
                "description": kwargs.get("description") or "",
                "location": kwargs.get("location") or "",
                "attendees": list(kwargs.get("attendees") or []),
                "html_link": "https://calendar.google.com/created-1",
                "artifacts": [{"artifact_id": "calendar:created-1", "label": "Client Review"}],
                "context_pack": {
                    "citations": [{"label": "calendar:Client Review", "url": "https://calendar.google.com/created-1"}],
                },
            }
        return {
            "status": "needs_confirmation",
            "calendar_id": kwargs.get("calendar_id") or "primary",
            "summary": kwargs.get("summary") or "",
            "start": kwargs.get("start") or "",
            "end": kwargs.get("end") or "",
            "description": kwargs.get("description") or "",
            "location": kwargs.get("location") or "",
            "attendees": list(kwargs.get("attendees") or []),
            "confirmation_required": True,
            "artifacts": [{"artifact_id": "calendar_draft:client-review", "label": "Client Review"}],
            "context_pack": {"citations": []},
        }

    def create_reminder(self, **kwargs):
        self.calls.append(("create_reminder", dict(kwargs)))
        if kwargs.get("confirmed"):
            return {
                "status": "completed",
                "reminder_id": "reminder-1",
                "title": kwargs.get("title") or "",
                "due_at": kwargs.get("due_at") or "",
                "priority": kwargs.get("priority") or "normal",
                "source": kwargs.get("source") or "chat",
                "artifacts": [{"artifact_id": "reminder-1", "label": "Reminder"}],
                "context_pack": {"citations": []},
            }
        return {
            "status": "needs_confirmation",
            "title": kwargs.get("title") or "",
            "due_at": kwargs.get("due_at") or "",
            "priority": kwargs.get("priority") or "normal",
            "source": kwargs.get("source") or "chat",
            "confirmation_required": True,
            "artifacts": [{"artifact_id": "reminder-preview", "label": "Reminder preview"}],
            "context_pack": {"citations": []},
        }

    def meeting_notes_summary(self, **kwargs):
        self.calls.append(("meeting_notes_summary", dict(kwargs)))
        return {
            "status": "completed",
            "title": kwargs.get("title") or "Meeting notes",
            "summary": "Decision: renew the client plan. Action: Alice sends proposal.",
            "decisions": ["Decision: renew the client plan"],
            "action_items": ["Action: Alice sends proposal"],
            "risks": ["Risk: legal review may delay signature"],
            "artifacts": [{"artifact_id": "meeting-notes-1", "label": "Renewal Sync"}],
            "context_pack": {"citations": [{"label": "office_assistant:Renewal Sync", "url": ""}]},
        }

    def compose_document(self, **kwargs):
        self.calls.append(("compose_document", dict(kwargs)))
        return {
            "status": "completed",
            "title": kwargs.get("title") or "Office document draft",
            "document_type": kwargs.get("document_type") or "document",
            "audience": kwargs.get("audience") or "",
            "tone": kwargs.get("tone") or "professional",
            "body_text": "Renewal Proposal\n\nPurpose\nDraft proposal for renewal.",
            "word_count": 7,
            "artifacts": [{"artifact_id": "document-draft-1", "label": "Renewal Proposal"}],
            "context_pack": {"citations": [{"label": "office_assistant:Renewal Proposal", "url": ""}]},
        }


def _prior_office_stats_turn() -> list[dict]:
    return [
        {
            "role": "assistant",
            "content": "Thong ke email hom nay: 1 email.",
            "meta": {
                "action": "office_email_stats_today",
                "office_action": {
                    "status": "completed",
                    "message_count": 1,
                    "items": [
                        {
                            "id": "msg-1",
                            "thread_id": "thread-1",
                            "subject": "Budget approval",
                            "from": "Boss <boss@example.com>",
                            "date": "2026-04-16T08:00:00Z",
                            "snippet": "Need approval before noon.",
                            "category": "action",
                            "web_url": "https://mail.google.com/mail/u/0/#inbox/msg-1",
                        }
                    ],
                    "context_pack": {"citations": []},
                },
            },
        }
    ]


def _prior_pending_calendar_turn() -> list[dict]:
    return [
        {
            "role": "assistant",
            "content": "Su kien lich da san sang nhung chua duoc xac nhan.",
            "meta": {
                "pending_action": {
                    "control_mode": "office",
                    "action": "create_calendar_event_confirmation",
                    "status": "pending",
                    "calendar_id": "primary",
                    "summary": "Client Review",
                    "start": "2026-04-17T10:00:00+07:00",
                    "end": "2026-04-17T11:00:00+07:00",
                    "description": "Review renewal plan.",
                    "location": "Google Meet",
                    "attendees": ["client@example.com"],
                    "evidence_artifacts": [{"artifact_id": "calendar_draft:client-review"}],
                }
            },
        }
    ]


def _prior_pending_reminder_turn() -> list[dict]:
    return [
        {
            "role": "assistant",
            "content": "Reminder da san sang nhung chua duoc xac nhan.",
            "meta": {
                "pending_action": {
                    "control_mode": "office",
                    "action": "create_reminder_confirmation",
                    "status": "pending",
                    "title": "Send renewal proposal",
                    "due_at": "2026-04-18T09:00:00+07:00",
                    "priority": "high",
                    "source": "chat",
                    "evidence_artifacts": [{"artifact_id": "reminder-preview"}],
                }
            },
        }
    ]


class OfficeTurnTests(unittest.IsolatedAsyncioTestCase):
    async def test_email_stats_request_routes_to_email_stats_today(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="thong ke email hom nay giup toi",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_email_stats_today")
        self.assertEqual(office.calls[0][0], "email_stats_today")
        self.assertEqual(office.calls[0][1]["query"], "newer_than:1d")
        self.assertIn("Thong ke email hom nay: 3 email.", result["content"])
        self.assertEqual(history.saved[0]["meta"]["office_action"]["message_count"], 3)

    async def test_inbox_triage_still_routes_to_email_triage(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="kiem tra inbox giup toi",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_email_triage")
        self.assertEqual(office.calls[0][0], "email_triage")
        self.assertIn("Da thong ke 2 email", result["content"])

    async def test_email_field_interaction_text_does_not_route_to_office_stats(self) -> None:
        result = await try_handle_office_turn(
            message="dien Email = demo@example.com tren facebook",
            session_id="telegram:42",
            turn_note={},
            history=SimpleNamespace(saved=[]),
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=_FakeOfficeModule(),
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNone(result)

    async def test_followup_detail_resolves_first_email_from_previous_office_action(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="chi tiet cai dau tien",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=_prior_office_stats_turn(),
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_followup_detail")
        self.assertEqual(office.calls, [])
        self.assertIn("Budget approval", result["content"])
        self.assertIn("Boss <boss@example.com>", result["content"])
        self.assertIn("Need approval before noon.", result["content"])
        self.assertEqual(history.saved[0]["meta"]["office_action"]["selected_item"]["id"], "msg-1")

    async def test_followup_draft_reply_uses_previous_email_item(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="soan tra loi nguoi do",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=_prior_office_stats_turn(),
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_draft_reply")
        self.assertEqual(office.calls[0][0], "draft_reply")
        self.assertEqual(office.calls[0][1]["message_id"], "msg-1")
        self.assertEqual(result["pending_action"]["control_mode"], "office")
        self.assertEqual(result["pending_action"]["action"], "send_email_confirmation")
        self.assertIn("Neu dong y", result["content"])

    async def test_followup_detail_without_office_context_is_ignored(self) -> None:
        result = await try_handle_office_turn(
            message="chi tiet cai dau tien",
            session_id="telegram:42",
            turn_note={},
            history=SimpleNamespace(saved=[]),
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=_FakeOfficeModule(),
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNone(result)

    async def test_create_calendar_event_request_returns_preview_pending_confirmation(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message=(
                "tao lich tieu de Client Review bat dau 2026-04-17T10:00:00+07:00 "
                "ket thuc 2026-04-17T11:00:00+07:00 dia diem Google Meet "
                "noi dung Review renewal plan voi client@example.com"
            ),
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_create_calendar_event")
        self.assertEqual(office.calls[0][0], "create_calendar_event")
        self.assertFalse(office.calls[0][1]["confirmed"])
        self.assertEqual(result["pending_action"]["action"], "create_calendar_event_confirmation")
        self.assertEqual(result["pending_action"]["summary"], "Client Review")
        self.assertIn("xac nhan tao lich", result["content"])

    async def test_confirm_create_calendar_event_uses_pending_action(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="xac nhan tao lich",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=_prior_pending_calendar_turn(),
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_create_calendar_event_confirmed")
        self.assertEqual(office.calls[0][0], "create_calendar_event")
        self.assertTrue(office.calls[0][1]["confirmed"])
        self.assertEqual(office.calls[0][1]["summary"], "Client Review")
        self.assertEqual(result["pending_action"]["status"], "cleared")
        self.assertIn("Da tao su kien lich", result["content"])

    async def test_create_reminder_request_returns_preview_pending_confirmation(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="nhac toi Send renewal proposal luc 2026-04-18T09:00:00+07:00 uu tien cao",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_create_reminder")
        self.assertEqual(office.calls[0][0], "create_reminder")
        self.assertFalse(office.calls[0][1]["confirmed"])
        self.assertEqual(result["pending_action"]["action"], "create_reminder_confirmation")
        self.assertEqual(result["pending_action"]["title"], "Send renewal proposal")
        self.assertIn("xac nhan nhac", result["content"])

    async def test_confirm_create_reminder_uses_pending_action(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="xac nhan nhac",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=_prior_pending_reminder_turn(),
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_create_reminder_confirmed")
        self.assertEqual(office.calls[0][0], "create_reminder")
        self.assertTrue(office.calls[0][1]["confirmed"])
        self.assertEqual(office.calls[0][1]["title"], "Send renewal proposal")
        self.assertEqual(result["pending_action"]["status"], "cleared")
        self.assertIn("Da luu reminder", result["content"])

    async def test_meeting_notes_request_routes_to_summary(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message=(
                "tom tat bien ban hop tieu de Renewal Sync noi dung "
                "Decision: renew the client plan. Action: Alice sends proposal. "
                "Risk: legal review may delay signature."
            ),
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_meeting_notes_summary")
        self.assertEqual(office.calls[0][0], "meeting_notes_summary")
        self.assertEqual(office.calls[0][1]["title"], "Renewal Sync")
        self.assertIn("Action items:", result["content"])
        self.assertIsNone(result["pending_action"])

    async def test_document_compose_request_routes_to_composer(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message=(
                "soan proposal tieu de Renewal Proposal noi dung "
                "De xuat gia han hop dong them mot quy va neu ro cac buoc tiep theo."
            ),
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=[],
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_compose_document")
        self.assertEqual(office.calls[0][0], "compose_document")
        self.assertEqual(office.calls[0][1]["title"], "Renewal Proposal")
        self.assertEqual(office.calls[0][1]["document_type"], "proposal")
        self.assertIn("Da soan ban nhap", result["content"])
        self.assertIsNone(result["pending_action"])


if __name__ == "__main__":
    unittest.main()
