import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.runtime.office_turns import _external_office_capability, _normalize_external_office_payload, try_handle_office_turn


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
                    "needs_attention": True,
                }
            ],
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

    def send_email(self, **kwargs):
        self.calls.append(("send_email", dict(kwargs)))
        return {
            "status": "completed",
            "recipient": kwargs.get("recipient") or "",
            "subject": kwargs.get("subject") or "",
            "body_text": kwargs.get("body_text") or "",
            "thread_id": kwargs.get("thread_id") or "",
            "message_id": "sent-msg-1",
            "detail": "Email sent successfully.",
            "artifacts": [{"artifact_id": "gmail:sent:msg-1", "label": "Sent email"}],
            "context_pack": {"citations": [{"label": "gmail:Sent email", "url": "https://mail.google.com/mail/u/0/#sent/sent-msg-1"}]},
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
    def test_external_office_mail_routes_use_live_skill_capabilities(self) -> None:
        self.assertEqual(_external_office_capability("office.email_stats_today"), "office_mail.mail_stats")
        self.assertEqual(_external_office_capability("office.email_triage"), "office_mail.triage_inbox")
        self.assertEqual(_external_office_capability("office.send_email"), "office_mail.send_test")

    async def test_route_envelope_skips_office_replanning_for_open_email_ui(self) -> None:
        history = SimpleNamespace(saved=[])
        with patch(
            "ecosystem.runtime.office_turns.plan_office_route",
            side_effect=AssertionError("plan_office_route should not run when route_envelope is valid"),
        ), patch(
            "ecosystem.runtime.office_turns.execute_browser_open_url_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "opened"}),
        ) as execute_browser_open_url_async:
            result = await try_handle_office_turn(
                message="mo gmail",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=_FakeOfficeModule(),
                is_confirmation_only=lambda _message: False,
                route_envelope={
                    "action_surface": "office",
                    "endpoint": "office.open_email_ui",
                    "arguments": {
                        "url": "https://mail.google.com/mail/u/0/#inbox",
                        "label": "Gmail inbox",
                    },
                    "confidence": 0.96,
                },
                event_emitter=lambda *_args, **_kwargs: None,
            )

        execute_browser_open_url_async.assert_awaited_once()
        self.assertEqual(result["action_surface"], "office")
        self.assertIn("Da mo", result["content"])

    async def test_open_email_ui_routes_via_execution_handoff(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns.plan_office_route",
            return_value=SimpleNamespace(
                endpoint="office.open_email_ui",
                arguments={
                    "url": "https://mail.google.com/mail/u/0/#inbox",
                    "label": "Gmail inbox",
                },
            ),
        ), patch(
            "ecosystem.runtime.office_turns.execute_browser_open_url_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "opened"}),
        ) as execute_browser_open_url_async:
            result = await try_handle_office_turn(
                message="mo gmail",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=_FakeOfficeModule(),
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_open_email_ui")
        execute_browser_open_url_async.assert_awaited_once()

    async def test_contract_only_mode_returns_none_when_office_route_envelope_missing(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns.plan_office_route",
            side_effect=AssertionError("plan_office_route should not run in contract-only mode"),
        ):
            result = await try_handle_office_turn(
                message="mo gmail",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=_FakeOfficeModule(),
                is_confirmation_only=lambda message: False,
                allow_route_replanning=False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNone(result)

    async def test_compose_email_ui_routes_via_execution_handoff(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns.plan_office_route",
            return_value=SimpleNamespace(
                endpoint="office.compose_email_ui",
                arguments={
                    "url": "https://mail.google.com/mail/u/0/?tf=cm&fs=1",
                    "label": "Gmail compose",
                    "recipient": "boss@example.com",
                    "subject": "Hello",
                    "body_text": "Test",
                },
            ),
        ), patch(
            "ecosystem.runtime.office_turns.execute_browser_open_url_async",
            new=AsyncMock(return_value={"status": "completed", "detail": "opened"}),
        ) as execute_browser_open_url_async:
            result = await try_handle_office_turn(
                message="soan email moi",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=_FakeOfficeModule(),
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_compose_email_ui")
        execute_browser_open_url_async.assert_awaited_once()

    async def test_email_stats_can_route_via_external_skill_repo(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_mail_skill",
            return_value={
                "status": "completed",
                "message_count": 4,
                "stats": {
                    "unread_count": 2,
                    "important_count": 1,
                    "attention_count": 2,
                    "attachment_count": 0,
                },
                "top_senders": [{"sender": "Ops <ops@example.com>", "count": 2}],
                "items": [],
                "context_pack": {"citations": []},
                "detail": "External office mail skill executed.",
            },
        ) as external_skill:
            result = await try_handle_office_turn(
                message="thong ke email hom nay giup toi",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_email_stats_today")
        self.assertEqual(external_skill.call_count, 1)
        self.assertIn("Thong ke email hom nay: 4 email.", result["content"])

    async def test_email_stats_can_route_via_external_skill_repo_with_live_mail_stats_schema(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_mail_skill",
            return_value={
                "status": "completed",
                "message_count": 35,
                "stats": {
                    "unread_count": 23,
                    "important_count": 15,
                    "attention_count": 15,
                    "attachment_count": 0,
                },
                "top_senders": [
                    {"sender": "Samsung Electronics Vietnam <samsungelectronics@vn.email.samsung.com>", "count": 4},
                    {"sender": "chetdep1984@gmail.com", "count": 4},
                ],
                "labels_summary": {"promotions": 13, "social": 3, "updates": 15, "unknown": 4},
            },
        ) as external_skill:
            result = await try_handle_office_turn(
                message="thong ke email hom nay giup toi",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_email_stats_today")
        self.assertEqual(external_skill.call_count, 1)
        self.assertIn("Thong ke email hom nay: 35 email.", result["content"])
        self.assertIn("- Chua doc: 23", result["content"])
        self.assertIn("Samsung Electronics Vietnam", result["content"])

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

    async def test_composite_email_triage_and_draft_reply_returns_pending_send(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message="doc inbox hom nay, tim email can chu y va soan mot email tra loi chuyen nghiep. Chua gui, chi preview truoc.",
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
        self.assertEqual(result["action"], "office_email_triage_draft_reply")
        self.assertEqual(office.calls[0][0], "email_triage")
        self.assertEqual(office.calls[1][0], "draft_reply")
        self.assertEqual(office.calls[1][1]["message_id"], "msg-1")
        self.assertEqual(result["pending_action"]["action"], "send_email_confirmation")
        self.assertIn("Da thong ke 2 email", result["content"])
        self.assertIn("Da soan nhap tra loi mail", result["content"])

    async def test_composite_email_triage_and_draft_reply_can_route_via_external_skill_repo(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_mail_skill",
            side_effect=[
                {
                    "status": "completed",
                    "message_count": 2,
                    "attention_count": 1,
                    "items": [
                        {
                            "id": "msg-1",
                            "thread_id": "thread-1",
                            "subject": "Budget approval",
                            "from": "Boss <boss@example.com>",
                            "needs_attention": True,
                            "category": "action",
                        }
                    ],
                    "context_pack": {"citations": []},
                },
                {
                    "status": "completed",
                    "message_id": "msg-1",
                    "draft": {
                        "recipient": "boss@example.com",
                        "subject": "Re: Budget approval",
                        "body_text": "Hi Boss,\nI will review and confirm before noon.",
                        "thread_id": "thread-1",
                    },
                    "artifacts": [{"artifact_id": "draft:msg-1"}],
                    "context_pack": {"citations": []},
                },
            ],
        ) as external_skill:
            result = await try_handle_office_turn(
                message="doc inbox hom nay, tim email can chu y va soan mot email tra loi chuyen nghiep. Chua gui, chi preview truoc.",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_email_triage_draft_reply")
        self.assertEqual(external_skill.call_count, 2)
        self.assertEqual(result["pending_action"]["action"], "send_email_confirmation")
        self.assertIn("Da thong ke 2 email", result["content"])

    async def test_composite_email_triage_and_draft_reply_can_route_via_live_mail_skill_schema(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_mail_skill",
            side_effect=[
                {
                    "status": "completed",
                    "message_count": 2,
                    "attention_count": 1,
                    "items": [
                        {
                            "id": "msg-1",
                            "thread_id": "thread-1",
                            "subject": "Budget approval",
                            "from": "Boss <boss@example.com>",
                            "date": "2026-04-16T08:00:00Z",
                            "snippet": "Need approval before noon.",
                            "category": "action",
                            "needs_attention": True,
                            "label_ids": ["INBOX"],
                            "priority": "high",
                        }
                    ],
                },
                {
                    "status": "completed",
                    "message_id": "msg-1",
                    "draft": {
                        "recipient": "Boss <boss@example.com>",
                        "subject": "Re: Budget approval",
                        "body_text": "Hi Boss,\nI will review and confirm before noon.",
                        "thread_id": "thread-1",
                    },
                    "detail": "Draft ready.",
                },
            ],
        ) as external_skill:
            result = await try_handle_office_turn(
                message="doc inbox hom nay, tim email can chu y va soan mot email tra loi chuyen nghiep. Chua gui, chi preview truoc.",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_email_triage_draft_reply")
        self.assertEqual(external_skill.call_count, 2)
        self.assertEqual(result["pending_action"]["action"], "send_email_confirmation")
        self.assertIn("Da thong ke 2 email", result["content"])
        self.assertIn("Da soan nhap tra loi mail.", result["content"])

    def test_normalize_live_send_test_schema_to_core_send_preview_shape(self) -> None:
        payload = _normalize_external_office_payload(
            "office.send_email",
            {
                "status": "confirmation_required",
                "preview": {
                    "to": "client@example.com",
                    "subject": "Follow-up",
                    "body": "Here is the requested update.",
                },
                "message_id": None,
            },
            original_parameters={
                "recipient": "client@example.com",
                "subject": "Follow-up",
                "body_text": "Here is the requested update.",
            },
        )

        self.assertEqual(payload["status"], "needs_confirmation")
        self.assertEqual(payload["recipient"], "client@example.com")
        self.assertEqual(payload["subject"], "Follow-up")
        self.assertEqual(payload["body_preview"], "Here is the requested update.")

    async def test_pending_send_accepts_ok_prefixed_confirmation_reply(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()
        prior_turns = [
            {
                "role": "assistant",
                "content": "Da soan nhap tra loi mail.",
                "meta": {
                    "pending_action": {
                        "control_mode": "office",
                        "action": "send_email_confirmation",
                        "status": "pending",
                        "summary": "Send drafted reply to boss@example.com",
                        "recipient": "boss@example.com",
                        "subject": "Re: Budget approval",
                        "body_text": "Hi Boss,\nI will review and confirm before noon.",
                        "thread_id": "thread-1",
                        "message_id": "msg-1",
                        "cc": [],
                        "bcc": [],
                        "evidence_artifacts": [{"artifact_id": "msg-1"}],
                    }
                },
            }
        ]

        result = await try_handle_office_turn(
            message="Ok, xac nhan gui email do.",
            session_id="telegram:42",
            turn_note={},
            history=history,
            kb=Mock(),
            memory_module=_FakeMemoryModule(),
            settings=SimpleNamespace(state_dir=None, outputs_dir=None),
            prior_turns=prior_turns,
            office_module=office,
            is_confirmation_only=lambda message: False,
            event_emitter=lambda *args, **kwargs: None,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_send_email_confirmed")
        self.assertEqual(office.calls[0][0], "send_email")
        self.assertEqual(office.calls[0][1]["recipient"], "boss@example.com")
        self.assertEqual(result["pending_action"]["status"], "cleared")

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

    async def test_create_calendar_event_can_route_via_external_skill_repo(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_calendar_skill",
            return_value={
                "status": "needs_confirmation",
                "detail": "External office calendar skill executed.",
                "calendar_id": "primary",
                "summary": "Client Review",
                "start": "2026-04-17T10:00:00+07:00",
                "end": "2026-04-17T11:00:00+07:00",
                "description": "Review renewal plan",
                "location": "Google Meet",
                "attendees": ["client@example.com"],
                "confirmation_required": True,
                "confirmed": False,
                "artifacts": [{"artifact_id": "calendar_draft:client-review", "label": "Client Review"}],
                "context_pack": {"citations": []},
            },
        ) as external_skill:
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
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_create_calendar_event")
        self.assertEqual(external_skill.call_count, 1)
        self.assertEqual(result["pending_action"]["action"], "create_calendar_event_confirmation")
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

    async def test_create_reminder_can_route_via_external_skill_repo(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_reminder_skill",
            return_value={
                "status": "needs_confirmation",
                "detail": "External office reminder skill executed.",
                "title": "Send renewal proposal",
                "due_at": "2026-04-18T09:00:00+07:00",
                "priority": "high",
                "source": "chat",
                "confirmation_required": True,
                "confirmed": False,
                "artifacts": [{"artifact_id": "reminder:send-renewal-proposal", "label": "Send renewal proposal"}],
                "context_pack": {"citations": []},
            },
        ) as external_skill:
            result = await try_handle_office_turn(
                message="nhac toi Send renewal proposal luc 2026-04-18T09:00:00+07:00 uu tien cao",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_create_reminder")
        self.assertEqual(external_skill.call_count, 1)
        self.assertEqual(result["pending_action"]["action"], "create_reminder_confirmation")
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

    async def test_meeting_notes_can_route_via_external_skill_repo(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_docs_skill",
            return_value={
                "status": "completed",
                "detail": "External office docs skill executed.",
                "title": "Renewal Sync",
                "summary": "Renewal approved with one legal follow-up.",
                "action_items": ["Alice sends proposal"],
                "decisions": ["Renew the client plan"],
                "risks": ["Legal review may delay signature"],
                "context_pack": {"citations": []},
            },
        ) as external_skill:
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
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_meeting_notes_summary")
        self.assertEqual(external_skill.call_count, 1)
        self.assertIn("Action items:", result["content"])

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

    async def test_google_docs_document_request_prefers_composer_over_drive_summary(self) -> None:
        history = SimpleNamespace(saved=[])
        office = _FakeOfficeModule()

        result = await try_handle_office_turn(
            message=(
                "Tu vi du o tren, hay viet giup toi mot tai lieu Word hoac Google Docs "
                "tom tat cach giai quyet van de do."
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

    async def test_document_compose_can_route_via_external_skill_repo(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns._execute_external_office_docs_skill",
            return_value={
                "status": "completed",
                "detail": "External office docs skill executed.",
                "title": "Renewal Proposal",
                "document_type": "proposal",
                "body_text": "Draft content for renewal proposal.",
                "context_pack": {"citations": []},
            },
        ) as external_skill:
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
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_compose_document")
        self.assertEqual(external_skill.call_count, 1)
        self.assertIn("Da soan ban nhap", result["content"])

    async def test_composite_drive_calendar_prompt_returns_partial_when_calendar_blocks(self) -> None:
        history = SimpleNamespace(saved=[])

        class _PartialOfficeModule(_FakeOfficeModule):
            def drive_summary(self, **kwargs):
                self.calls.append(("drive_summary", dict(kwargs)))
                return {
                    "status": "completed",
                    "file_count": 2,
                    "categories": {"report": 2},
                    "highlights": [{"name": "Q2 Planning Report", "category": "report"}],
                    "items": [{"name": "Q2 Planning Report", "category": "report"}],
                    "context_pack": {"citations": []},
                }

            def calendar_agenda(self, **kwargs):
                self.calls.append(("calendar_agenda", dict(kwargs)))
                return {
                    "status": "blocked",
                    "detail": "Google Calendar connector is missing an OAuth token file.",
                    "event_count": 0,
                    "items": [],
                    "context_pack": {"citations": []},
                }

        office = _PartialOfficeModule()

        result = await try_handle_office_turn(
            message="tom tat cac file Drive gan day lien quan den ke hoach hoac bao cao, roi xem lich ngay mai va chuan bi brief cho cuoc hop quan trong nhat.",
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
        self.assertEqual(result["action"], "office_drive_calendar_meeting_prep")
        self.assertEqual(office.calls[0][0], "drive_summary")
        self.assertEqual(office.calls[1][0], "calendar_agenda")
        self.assertEqual(result["office_action"]["status"], "partial")
        self.assertIn("Da tong hop 2 file/tai lieu lien quan.", result["content"])
        self.assertIn("missing an OAuth token file", result["content"])

    async def test_composite_drive_calendar_prompt_can_use_external_calendar_skill(self) -> None:
        history = SimpleNamespace(saved=[])

        with patch(
            "ecosystem.runtime.office_turns.OfficeAssistantModule.drive_summary",
            return_value={
                "status": "completed",
                "file_count": 2,
                "categories": {"report": 2},
                "highlights": [{"name": "Q2 Planning Report", "category": "report"}],
                "items": [{"name": "Q2 Planning Report", "category": "report"}],
                "context_pack": {"citations": []},
            },
        ), patch(
            "ecosystem.runtime.office_turns._execute_external_office_calendar_skill",
            side_effect=[
                {
                    "status": "completed",
                    "event_count": 1,
                    "items": [{"id": "event-1", "summary": "Client Review"}],
                    "context_pack": {"citations": []},
                },
                {
                    "status": "completed",
                    "detail": "Meeting prep ready | event=Client Review",
                    "meeting_found": True,
                    "meeting_event": {"id": "event-1", "summary": "Client Review"},
                    "checklist": ["Review previous emails."],
                    "context_pack": {"citations": []},
                },
            ],
        ) as external_calendar:
            result = await try_handle_office_turn(
                message="tom tat cac file Drive gan day lien quan den ke hoach hoac bao cao, roi xem lich ngay mai va chuan bi brief cho cuoc hop quan trong nhat.",
                session_id="telegram:42",
                turn_note={},
                history=history,
                kb=Mock(),
                memory_module=_FakeMemoryModule(),
                settings=SimpleNamespace(state_dir=None, outputs_dir=None),
                prior_turns=[],
                office_module=None,
                is_confirmation_only=lambda message: False,
                event_emitter=lambda *args, **kwargs: None,
            )

        self.assertIsNotNone(result)
        self.assertEqual(result["action"], "office_drive_calendar_meeting_prep")
        self.assertEqual(external_calendar.call_count, 2)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertIn("Da tong hop 2 file/tai lieu lien quan.", result["content"])


if __name__ == "__main__":
    unittest.main()
