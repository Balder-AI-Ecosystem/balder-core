from __future__ import annotations

import unittest

from ecosystem.runtime.office_route_contract import OfficeRouteEnvelope, plan_office_route


def _helper_overrides(**overrides):
    defaults = {
        "looks_like_cancel_send": lambda _message: False,
        "looks_like_confirm_send": lambda _message, _check: False,
        "looks_like_cancel_calendar_event": lambda _message: False,
        "looks_like_confirm_calendar_event": lambda _message, _check: False,
        "looks_like_cancel_reminder": lambda _message: False,
        "looks_like_confirm_reminder": lambda _message, _check: False,
        "looks_like_email_triage_request": lambda _message: False,
        "looks_like_draft_reply_request": lambda _message: False,
        "normalize": lambda message: str(message or "").lower(),
        "looks_like_drive_summary_request": lambda _message: False,
        "looks_like_calendar_agenda_request": lambda _message: False,
        "looks_like_followup_draft_reply": lambda _message: False,
        "looks_like_followup_detail": lambda _message: False,
        "extract_create_calendar_request": lambda _message: None,
        "extract_reminder_request": lambda _message: None,
        "looks_like_daily_brief_request": lambda _message: False,
        "extract_email_stats_request": lambda _message: None,
        "extract_email_triage_request": lambda _message: None,
        "extract_calendar_agenda_request": lambda _message: None,
        "extract_meeting_notes_request": lambda _message: None,
        "extract_document_compose_request": lambda _message: None,
        "extract_meeting_prep_request": lambda _message: None,
        "extract_drive_summary_request": lambda _message: None,
        "extract_draft_reply_request": lambda _message: None,
        "extract_send_email_request": lambda _message: None,
        "extract_open_email_ui_request": lambda _message: None,
        "extract_compose_email_ui_request": lambda _message: None,
    }
    defaults.update(overrides)
    return defaults


def _legacy_office_baseline_endpoint(*, message: str, latest_office_action, extract_create_calendar_request, extract_draft_reply_request):
    if extract_create_calendar_request(message) is not None:
        return "office.create_calendar_event"
    if extract_draft_reply_request(message) is not None:
        return "office.draft_reply"
    return None


class OfficeRouteContractTests(unittest.TestCase):
    def test_planner_beats_legacy_for_followup_draft_reply(self) -> None:
        helpers = _helper_overrides(
            looks_like_followup_draft_reply=lambda _message: True,
        )
        latest_office_action = {"workflow": "office_email_triage", "items": [{"id": "msg-2"}]}

        route = plan_office_route(
            message="soan tra loi email thu 2",
            prior_turns=[],
            pending_send=None,
            pending_calendar_event=None,
            pending_reminder=None,
            latest_office_action=latest_office_action,
            is_confirmation_only=lambda _message: False,
            **helpers,
        )

        legacy_endpoint = _legacy_office_baseline_endpoint(
            message="soan tra loi email thu 2",
            latest_office_action=latest_office_action,
            extract_create_calendar_request=helpers["extract_create_calendar_request"],
            extract_draft_reply_request=helpers["extract_draft_reply_request"],
        )

        self.assertIsNone(legacy_endpoint)
        self.assertIsNotNone(route)
        self.assertEqual(route.endpoint, "office.followup.draft_reply")

    def test_planner_returns_calendar_endpoint_with_arguments(self) -> None:
        request = {
            "summary": "Demo sync",
            "start": "2026-04-20T09:00:00",
            "end": "2026-04-20T09:30:00",
            "description": "Sprint sync",
            "location": "Meet",
            "attendees": ["dev@example.com"],
            "calendar_id": "primary",
        }
        helpers = _helper_overrides(
            extract_create_calendar_request=lambda _message: request,
        )

        route = plan_office_route(
            message="tao lich hop demo sync",
            prior_turns=[],
            pending_send=None,
            pending_calendar_event=None,
            pending_reminder=None,
            latest_office_action=None,
            is_confirmation_only=lambda _message: False,
            **helpers,
        )

        self.assertEqual(route.endpoint, "office.create_calendar_event")
        self.assertEqual(route.arguments["summary"], "Demo sync")
        self.assertEqual(route.arguments["attendees"], ["dev@example.com"])

    def test_envelope_to_dict(self) -> None:
        envelope = OfficeRouteEnvelope(endpoint="office.daily_brief", arguments={"scope": "today"}, confidence=0.8)
        payload = envelope.to_dict()
        self.assertEqual(payload["endpoint"], "office.daily_brief")
        self.assertEqual(payload["arguments"], {"scope": "today"})

    def test_planner_prefers_open_email_ui_over_triage(self) -> None:
        helpers = _helper_overrides(
            extract_open_email_ui_request=lambda _message: {"url": "https://mail.google.com/mail/u/0/#inbox", "label": "Gmail inbox"},
            looks_like_email_triage_request=lambda _message: True,
            extract_email_triage_request=lambda _message: {"query": "in:inbox", "max_results": 20},
        )

        route = plan_office_route(
            message="mo email cho toi",
            prior_turns=[],
            pending_send=None,
            pending_calendar_event=None,
            pending_reminder=None,
            latest_office_action=None,
            is_confirmation_only=lambda _message: False,
            **helpers,
        )

        self.assertIsNotNone(route)
        self.assertEqual(route.endpoint, "office.open_email_ui")
        self.assertEqual(route.arguments["label"], "Gmail inbox")

    def test_planner_prefers_compose_email_ui_before_send_preview(self) -> None:
        helpers = _helper_overrides(
            extract_compose_email_ui_request=lambda _message: {
                "url": "https://mail.google.com/mail/u/0/?tf=cm&fs=1&to=dev%40example.com",
                "label": "Gmail compose",
                "recipient": "dev@example.com",
            },
            extract_send_email_request=lambda _message: {
                "recipient": "dev@example.com",
                "subject": "Hello",
                "body_text": "Body",
            },
        )

        route = plan_office_route(
            message="viet email cho dev@example.com",
            prior_turns=[],
            pending_send=None,
            pending_calendar_event=None,
            pending_reminder=None,
            latest_office_action=None,
            is_confirmation_only=lambda _message: False,
            **helpers,
        )

        self.assertIsNotNone(route)
        self.assertEqual(route.endpoint, "office.compose_email_ui")
        self.assertEqual(route.arguments["recipient"], "dev@example.com")

    def test_planner_prefers_email_triage_draft_composite_before_document_compose(self) -> None:
        helpers = _helper_overrides(
            normalize=lambda message: str(message or "").lower(),
            extract_email_triage_request=lambda _message: {"query": "in:inbox newer_than:1d", "max_results": 5},
            extract_draft_reply_request=lambda _message: None,
            looks_like_draft_reply_request=lambda _message: False,
            extract_document_compose_request=lambda _message: {"title": "Wrong", "brief": "Wrong branch"},
        )

        route = plan_office_route(
            message="doc inbox hom nay, tim email can chu y va soan mot email tra loi chuyen nghiep",
            prior_turns=[],
            pending_send=None,
            pending_calendar_event=None,
            pending_reminder=None,
            latest_office_action=None,
            is_confirmation_only=lambda _message: False,
            **helpers,
        )

        self.assertIsNotNone(route)
        self.assertEqual(route.endpoint, "office.composite.email_triage_draft_reply")

    def test_planner_prefers_drive_calendar_composite_before_email_triage(self) -> None:
        helpers = _helper_overrides(
            extract_drive_summary_request=lambda _message: {"query": "name contains 'q2'", "page_size": 5},
            extract_calendar_agenda_request=lambda _message: {"calendar_id": "primary", "days_ahead": 2},
            extract_email_triage_request=lambda _message: {"query": "in:inbox", "max_results": 5},
        )

        route = plan_office_route(
            message="tom tat file Drive roi xem lich ngay mai va chuan bi brief hop",
            prior_turns=[],
            pending_send=None,
            pending_calendar_event=None,
            pending_reminder=None,
            latest_office_action=None,
            is_confirmation_only=lambda _message: False,
            **helpers,
        )

        self.assertIsNotNone(route)
        self.assertEqual(route.endpoint, "office.composite.drive_calendar_meeting_prep")


if __name__ == "__main__":
    unittest.main()
