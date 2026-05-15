import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from ecosystem.config import get_settings
from ecosystem.domains.memory import ChatHistory
from ecosystem.runtime import orchestrator
from ecosystem.runtime.office_turns import try_handle_office_turn


class _FakeMemoryModule:
    def save_history_message(self, history, role: str, message: str, *, meta=None) -> None:
        history.save(role, message, meta=meta)

    def assess_grounding(self, kb, knowledge_hits, **kwargs):
        del kb, knowledge_hits, kwargs
        return {"mode": "grounded", "confidence": 1.0}

    def knowledge_conflict_score(self, kb) -> float:
        del kb
        return 0.0


class _FakeOfficeModule:
    def __init__(self) -> None:
        self.send_calls: list[dict] = []
        self.draft_calls: list[dict] = []
        self.email_triage_calls: list[dict] = []
        self.drive_summary_calls: list[dict] = []
        self.calendar_agenda_calls: list[dict] = []
        self.meeting_prep_calls: list[dict] = []
        self.daily_brief_calls: list[dict] = []

    def send_email(
        self,
        *,
        recipient: str,
        subject: str,
        body_text: str,
        cc=None,
        bcc=None,
        thread_id: str = "",
        confirmed: bool = False,
        context_scope: dict | None = None,
        evidence_artifacts: list[dict] | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        artifacts = [dict(item) for item in list(evidence_artifacts or []) if isinstance(item, dict)]
        artifacts.append(
            {
                "artifact_id": f"draft:{recipient}:{subject}",
                "artifact_type": "email_draft",
                "source": "office_assistant",
                "citation": {
                    "label": f"office_assistant:{subject}",
                    "url": "",
                },
            }
        )
        payload = {
            "recipient": recipient,
            "subject": subject,
            "body_text": body_text,
            "cc": list(cc or []),
            "bcc": list(bcc or []),
            "thread_id": thread_id,
            "confirmed": confirmed,
            "context_scope": dict(context_scope or {}),
            "evidence_artifacts": artifacts,
        }
        self.send_calls.append(payload)
        if not confirmed:
            return {
                "status": "needs_confirmation",
                "detail": f"Email to {recipient} is ready but not confirmed.",
                "recipient": recipient,
                "subject": subject,
                "cc": list(cc or []),
                "bcc": list(bcc or []),
                "thread_id": thread_id,
                "body_preview": body_text,
                "confirmation_required": True,
                "artifacts": artifacts,
                "context_pack": {
                    "citations": [
                        {
                            "artifact_id": str(item.get("artifact_id") or ""),
                            "artifact_type": str(item.get("artifact_type") or ""),
                            "label": str(dict(item.get("citation") or {}).get("label") or ""),
                            "url": str(dict(item.get("citation") or {}).get("url") or ""),
                        }
                        for item in artifacts
                    ]
                },
            }
        return {
            "status": "completed",
            "detail": f"Sent Gmail email to {recipient}.",
            "recipient": recipient,
            "subject": subject,
            "thread_id": thread_id,
            "message_id": "sent-1",
            "label_ids": ["SENT"],
            "body_preview": body_text,
            "artifacts": artifacts,
            "context_pack": {
                "citations": [
                    {
                        "artifact_id": str(item.get("artifact_id") or ""),
                        "artifact_type": str(item.get("artifact_type") or ""),
                        "label": str(dict(item.get("citation") or {}).get("label") or ""),
                        "url": str(dict(item.get("citation") or {}).get("url") or ""),
                    }
                    for item in artifacts
                ]
            },
        }

    def draft_reply(
        self,
        *,
        message_id: str,
        instruction: str = "",
        tone: str = "professional",
        context_scope: dict | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        self.draft_calls.append(
            {
                "message_id": message_id,
                "instruction": instruction,
                "tone": tone,
                "context_scope": dict(context_scope or {}),
            }
        )
        return {
            "status": "completed",
            "detail": "Draft reply prepared for client@example.com.",
            "message_id": message_id,
            "draft": {
                "recipient": "client@example.com",
                "subject": "Re: Revised proposal",
                "body_text": instruction or "I will send the revised proposal by EOD.",
                "thread_id": "thread-1",
                "tone": tone,
                "instruction": instruction,
            },
            "artifacts": [
                {
                    "artifact_id": message_id,
                    "artifact_type": "gmail_message",
                    "source": "gmail",
                    "citation": {
                        "label": "gmail:Revised proposal",
                        "url": "https://mail.google.com/mail/u/0/#inbox/msg-1",
                    },
                }
            ],
            "context_pack": {
                "citations": [
                    {
                        "artifact_id": message_id,
                        "artifact_type": "gmail_message",
                        "label": "gmail:Revised proposal",
                        "url": "https://mail.google.com/mail/u/0/#inbox/msg-1",
                    }
                ]
            },
        }

    def email_triage(
        self,
        *,
        query: str = "",
        max_results: int = 5,
        context_scope: dict | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        self.email_triage_calls.append(
            {"query": query, "max_results": max_results, "context_scope": dict(context_scope or {})}
        )
        return {
            "status": "completed",
            "detail": "Triaged inbox.",
            "message_count": 2,
            "attention_count": 1,
            "items": [
                {
                    "id": "msg-1",
                    "subject": "Budget review",
                    "from": "boss@example.com",
                    "category": "primary",
                },
                {
                    "id": "msg-2",
                    "subject": "System update",
                    "from": "ops@example.com",
                    "category": "updates",
                },
            ],
            "highlights": [
                {
                    "id": "msg-1",
                    "subject": "Budget review",
                    "from": "boss@example.com",
                }
            ],
        }

    def calendar_agenda(
        self,
        *,
        calendar_id: str = "primary",
        days_ahead: int = 1,
        max_results: int = 5,
        context_scope: dict | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        self.calendar_agenda_calls.append(
            {
                "calendar_id": calendar_id,
                "days_ahead": days_ahead,
                "max_results": max_results,
                "context_scope": dict(context_scope or {}),
            }
        )
        return {
            "status": "completed",
            "detail": "Agenda ready.",
            "event_count": 1,
            "items": [
                {
                    "id": "event-1",
                    "summary": "Daily Standup",
                    "start": "2026-04-15T09:00:00+07:00",
                }
            ],
        }

    def drive_summary(
        self,
        *,
        query: str = "",
        page_size: int = 5,
        modified_within_days: int = 7,
        context_scope: dict | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        self.drive_summary_calls.append(
            {
                "query": query,
                "page_size": page_size,
                "modified_within_days": modified_within_days,
                "context_scope": dict(context_scope or {}),
            }
        )
        return {
            "status": "completed",
            "detail": "Drive summary ready.",
            "file_count": 2,
            "categories": {"presentation": 1, "pdf": 1},
            "highlights": [
                {
                    "id": "file-1",
                    "name": "Q2 Board Report",
                    "category": "presentation",
                },
                {
                    "id": "file-2",
                    "name": "Roadmap Summary",
                    "category": "pdf",
                },
            ],
        }

    def meeting_prep(
        self,
        *,
        event_id: str = "",
        calendar_id: str = "primary",
        days_ahead: int = 7,
        context_scope: dict | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        self.meeting_prep_calls.append(
            {
                "event_id": event_id,
                "calendar_id": calendar_id,
                "days_ahead": days_ahead,
                "context_scope": dict(context_scope or {}),
            }
        )
        return {
            "status": "completed",
            "detail": "Meeting prep ready.",
            "meeting_found": True,
            "meeting_event": {
                "id": event_id or "event-1",
                "summary": "Planning Sync",
                "start": "2026-04-15T14:00:00+07:00",
            },
            "checklist": [
                "Review the event goal: Planning Sync.",
                "Open and verify the meeting link before the session starts.",
            ],
        }

    def daily_brief(
        self,
        *,
        context_scope: dict | None = None,
        timeout_seconds: int = 20,
    ) -> dict:
        del timeout_seconds
        self.daily_brief_calls.append({"context_scope": dict(context_scope or {})})
        return {
            "status": "partial",
            "detail": "Daily brief built.",
            "focus_items": {
                "emails": [{"subject": "Budget review"}],
                "drive_files": [{"name": "Q2 deck"}],
                "calendar_events": [{"summary": "Planning Sync"}],
            },
            "recommendations": [
                "Review high-attention inbox threads first.",
                "Check upcoming calendar events before committing to follow-ups.",
            ],
        }


class OfficeChatBridgeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.settings = get_settings()
        self.root = self.settings.tmp_dir / f"office_chat_bridge_{uuid.uuid4().hex}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.history = ChatHistory(self.root / "session.json")
        self.memory_module = _FakeMemoryModule()
        self.kb = object()
        self.turn_note = {"last_mode": "unknown", "open_loop": ""}
        self.office_module = _FakeOfficeModule()

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    async def test_send_email_chat_flow_requires_confirmation_then_sends(self) -> None:
        first = await try_handle_office_turn(
            message="gui mail den client@example.com tieu de Follow-up noi dung Here is the requested update.",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(first)
        self.assertEqual(first["office_action"]["status"], "needs_confirmation")
        self.assertEqual(first["pending_action"]["recipient"], "client@example.com")
        self.assertIn("xac nhan gui mail", first["content"])
        self.assertIn("Bang chung:", first["content"])
        self.assertIn("office_assistant:Follow-up", first["content"])

        confirm = await try_handle_office_turn(
            message="xac nhan gui mail",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=self.history.list_recent(limit=6),
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(confirm)
        self.assertEqual(confirm["office_action"]["status"], "completed")
        self.assertIn("Da gui email den client@example.com", confirm["content"])
        self.assertIn("Bang chung:", confirm["content"])
        self.assertEqual(len(self.office_module.send_calls), 2)
        self.assertTrue(self.office_module.send_calls[-1]["confirmed"])
        self.assertEqual(self.office_module.send_calls[-1]["evidence_artifacts"][0]["artifact_type"], "email_draft")

    async def test_send_email_chat_flow_accepts_natural_vietnamese_request(self) -> None:
        first = await try_handle_office_turn(
            message="gửi giúp tôi email cho client@example.com với tiêu đề Follow-up và nội dung Here is the requested update.",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(first)
        self.assertEqual(first["office_action"]["status"], "needs_confirmation")
        self.assertEqual(first["pending_action"]["recipient"], "client@example.com")
        self.assertEqual(self.office_module.send_calls[0]["subject"], "Follow-up")
        self.assertIn("Bang chung:", first["content"])

        confirm = await try_handle_office_turn(
            message="ok gui di",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=self.history.list_recent(limit=6),
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(confirm)
        self.assertEqual(confirm["office_action"]["status"], "completed")
        self.assertTrue(self.office_module.send_calls[-1]["confirmed"])

    async def test_draft_reply_chat_flow_stores_pending_send(self) -> None:
        result = await try_handle_office_turn(
            message="soan tra loi mail msg-1 noi dung I will send the revised proposal by EOD.",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertEqual(result["pending_action"]["message_id"], "msg-1")
        self.assertEqual(result["pending_action"]["recipient"], "client@example.com")
        self.assertEqual(result["pending_action"]["evidence_artifacts"][0]["artifact_type"], "gmail_message")
        self.assertIn("Da soan nhap tra loi mail", result["content"])
        self.assertIn("Bang chung:", result["content"])
        self.assertIn("gmail:Revised proposal", result["content"])

    async def test_draft_reply_chat_flow_accepts_natural_vietnamese_request(self) -> None:
        result = await try_handle_office_turn(
            message="soạn trả lời email msg-1 rằng I will send the revised proposal by EOD.",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertEqual(result["pending_action"]["message_id"], "msg-1")
        self.assertEqual(
            self.office_module.draft_calls[0],
            {
                "message_id": "msg-1",
                "instruction": "I will send the revised proposal by EOD.",
                "tone": "professional",
                "context_scope": {
                    "user_id": None,
                    "account_id": "google_workspace:primary",
                    "channel_id": "chat",
                    "thread_id": None,
                    "session_id": "office-chat",
                    "provider": "chat",
                },
            },
        )

    async def test_email_triage_chat_flow_accepts_natural_request(self) -> None:
        result = await try_handle_office_turn(
            message="thong ke email hom nay va phan loai email giup toi",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertEqual(
            self.office_module.email_triage_calls[0],
            {
                "query": "in:inbox newer_than:1d",
                "max_results": 20,
                "context_scope": {
                    "user_id": None,
                    "account_id": "google_workspace:primary",
                    "channel_id": "chat",
                    "thread_id": None,
                    "session_id": "office-chat",
                    "provider": "chat",
                },
            },
        )
        self.assertIn("primary: 1", result["content"])
        self.assertIn("updates: 1", result["content"])

    async def test_calendar_agenda_chat_flow_accepts_natural_request(self) -> None:
        result = await try_handle_office_turn(
            message="xem lich ngay mai giup toi",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertEqual(
            self.office_module.calendar_agenda_calls[0],
            {
                "calendar_id": "primary",
                "days_ahead": 2,
                "max_results": 5,
                "context_scope": {
                    "user_id": None,
                    "account_id": "google_workspace:primary",
                    "channel_id": "chat",
                    "thread_id": None,
                    "session_id": "office-chat",
                    "provider": "chat",
                },
            },
        )
        self.assertIn("Daily Standup", result["content"])

    async def test_meeting_prep_chat_flow_accepts_natural_request(self) -> None:
        result = await try_handle_office_turn(
            message="chuan bi hop event-9 cho toi",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertEqual(
            self.office_module.meeting_prep_calls[0],
            {
                "event_id": "event-9",
                "calendar_id": "primary",
                "days_ahead": 7,
                "context_scope": {
                    "user_id": None,
                    "account_id": "google_workspace:primary",
                    "channel_id": "chat",
                    "thread_id": None,
                    "session_id": "office-chat",
                    "provider": "chat",
                },
            },
        )
        self.assertIn("Planning Sync", result["content"])

    async def test_drive_summary_chat_flow_accepts_natural_request(self) -> None:
        result = await try_handle_office_turn(
            message="phan tich bao cao q2 giup toi",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "completed")
        self.assertEqual(
            self.office_module.drive_summary_calls[0],
            {
                "query": "(name contains 'q2') and trashed=false",
                "page_size": 5,
                "modified_within_days": 14,
                "context_scope": {
                    "user_id": None,
                    "account_id": "google_workspace:primary",
                    "channel_id": "chat",
                    "thread_id": None,
                    "session_id": "office-chat",
                    "provider": "chat",
                },
            },
        )
        self.assertIn("Q2 Board Report", result["content"])
        self.assertIn("presentation: 1", result["content"])

    async def test_daily_brief_chat_flow_accepts_natural_request(self) -> None:
        result = await try_handle_office_turn(
            message="cho toi daily brief hom nay",
            session_id="office-chat",
            turn_note=self.turn_note,
            history=self.history,
            kb=self.kb,
            memory_module=self.memory_module,
            settings=self.settings,
            prior_turns=[],
            office_module=self.office_module,
            is_confirmation_only=orchestrator._is_confirmation_only,
        )

        self.assertIsNotNone(result)
        self.assertEqual(result["office_action"]["status"], "partial")
        self.assertEqual(
            self.office_module.daily_brief_calls,
            [
                {
                    "context_scope": {
                        "user_id": None,
                        "account_id": "google_workspace:primary",
                        "channel_id": "chat",
                        "thread_id": None,
                        "session_id": "office-chat",
                        "provider": "chat",
                    }
                }
            ],
        )
        self.assertIn("office brief", result["content"].lower())


class OfficeChatOrchestratorPlumbingTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_prefers_office_short_circuit_before_navigation(self) -> None:
        office_result = {
            "content": "office-response",
            "model": "office_assistant",
            "mode": "chat",
            "control_mode": "chat",
            "action": "office_send_email",
            "intent": "office_send_email",
            "complexity": "low",
            "session_id": "operator-a",
            "turn_note": {},
            "pending_action": None,
            "desktop_action": None,
            "self_query_type": None,
            "reasoning_escalation": {"should_escalate": False},
            "reasoning_advisory": {"used": False},
            "grounding": {"mode": "grounded", "confidence": 1.0},
            "knowledge_hits": [],
            "office_action": {"status": "needs_confirmation"},
            "turn_kind": "action",
            "action_surface": "office",
            "domain_bucket": "work",
            "handler_family": "office_email",
        }
        with patch("ecosystem.runtime.orchestrator.try_handle_office_turn", new=AsyncMock(return_value=office_result)) as office_mock:
            with patch("ecosystem.runtime.orchestrator.try_handle_navigation_turn", new=AsyncMock(return_value=None)) as navigation_mock:
                result = await orchestrator._run_turn_traced(
                    "gui mail den client@example.com tieu de Follow-up noi dung Here is the requested update.",
                    session_id="operator-a",
                )
        self.assertEqual(result["content"], "office-response")
        self.assertEqual(result["action_surface"], "office")
        office_mock.assert_awaited_once()
        navigation_mock.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
