from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable


@dataclass(frozen=True)
class OfficeRouteEnvelope:
    endpoint: str
    arguments: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    routing_source: str = "office_route_contract"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def plan_office_route(
    *,
    message: str,
    prior_turns: list[dict[str, Any]],
    pending_send: dict[str, Any] | None,
    pending_calendar_event: dict[str, Any] | None,
    pending_reminder: dict[str, Any] | None,
    latest_office_action: dict[str, Any] | None,
    is_confirmation_only,
    looks_like_cancel_send: Callable[[str], bool],
    looks_like_confirm_send: Callable[[str, Callable[[str], bool]], bool],
    looks_like_cancel_calendar_event: Callable[[str], bool],
    looks_like_confirm_calendar_event: Callable[[str, Callable[[str], bool]], bool],
    looks_like_cancel_reminder: Callable[[str], bool],
    looks_like_confirm_reminder: Callable[[str, Callable[[str], bool]], bool],
    looks_like_email_triage_request: Callable[[str], bool],
    looks_like_draft_reply_request: Callable[[str], bool],
    normalize: Callable[[str], str],
    looks_like_drive_summary_request: Callable[[str], bool],
    looks_like_calendar_agenda_request: Callable[[str], bool],
    looks_like_followup_draft_reply: Callable[[str], bool],
    looks_like_followup_detail: Callable[[str], bool],
    extract_create_calendar_request: Callable[[str], dict[str, Any] | None],
    extract_reminder_request: Callable[[str], dict[str, Any] | None],
    looks_like_daily_brief_request: Callable[[str], bool],
    extract_email_stats_request: Callable[[str], dict[str, Any] | None],
    extract_email_triage_request: Callable[[str], dict[str, Any] | None],
    extract_calendar_agenda_request: Callable[[str], dict[str, Any] | None],
    extract_meeting_notes_request: Callable[[str], dict[str, Any] | None],
    extract_document_compose_request: Callable[[str], dict[str, Any] | None],
    extract_meeting_prep_request: Callable[[str], dict[str, Any] | None],
    extract_drive_summary_request: Callable[[str], dict[str, Any] | None],
    extract_draft_reply_request: Callable[[str], dict[str, Any] | None],
    extract_send_email_request: Callable[[str], dict[str, Any] | None],
    extract_open_email_ui_request: Callable[[str], dict[str, Any] | None],
    extract_compose_email_ui_request: Callable[[str], dict[str, Any] | None],
) -> OfficeRouteEnvelope | None:
    if pending_send and looks_like_cancel_send(message):
        return OfficeRouteEnvelope("office.pending.send.cancel", confidence=1.0)
    if pending_send and looks_like_confirm_send(message, is_confirmation_only):
        return OfficeRouteEnvelope("office.pending.send.confirm", confidence=1.0)

    if pending_calendar_event and looks_like_cancel_calendar_event(message):
        return OfficeRouteEnvelope("office.pending.calendar.cancel", confidence=1.0)
    if pending_calendar_event and looks_like_confirm_calendar_event(message, is_confirmation_only):
        return OfficeRouteEnvelope("office.pending.calendar.confirm", confidence=1.0)

    if pending_reminder and looks_like_cancel_reminder(message):
        return OfficeRouteEnvelope("office.pending.reminder.cancel", confidence=1.0)
    if pending_reminder and looks_like_confirm_reminder(message, is_confirmation_only):
        return OfficeRouteEnvelope("office.pending.reminder.confirm", confidence=1.0)

    normalized = normalize(message)

    if latest_office_action and looks_like_followup_draft_reply(message):
        return OfficeRouteEnvelope("office.followup.draft_reply", confidence=0.82)

    if latest_office_action and looks_like_followup_detail(message):
        return OfficeRouteEnvelope("office.followup.detail", confidence=0.82)

    open_email_ui_request = extract_open_email_ui_request(message)
    if open_email_ui_request is not None:
        return OfficeRouteEnvelope("office.open_email_ui", arguments=open_email_ui_request, confidence=0.9)

    compose_email_ui_request = extract_compose_email_ui_request(message)
    if compose_email_ui_request is not None:
        return OfficeRouteEnvelope("office.compose_email_ui", arguments=compose_email_ui_request, confidence=0.9)

    create_calendar_request = extract_create_calendar_request(message)
    if create_calendar_request is not None:
        return OfficeRouteEnvelope("office.create_calendar_event", arguments=create_calendar_request, confidence=0.88)

    reminder_request = extract_reminder_request(message)
    if reminder_request is not None:
        return OfficeRouteEnvelope("office.create_reminder", arguments=reminder_request, confidence=0.88)

    if looks_like_daily_brief_request(message):
        return OfficeRouteEnvelope("office.daily_brief", arguments={}, confidence=0.85)

    email_triage_request = extract_email_triage_request(message)
    draft_request = extract_draft_reply_request(message)
    draft_reply_intent = (
        draft_request is not None
        or looks_like_draft_reply_request(message)
        or (
            ("email" in normalized or "mail" in normalized or "inbox" in normalized)
            and ("soan" in normalized or "draft" in normalized or "viet" in normalized)
            and ("tra loi" in normalized or "reply" in normalized)
        )
    )
    if email_triage_request is not None and draft_reply_intent:
        return OfficeRouteEnvelope(
            "office.composite.email_triage_draft_reply",
            arguments={
                "triage_request": email_triage_request,
                "draft_request": draft_request or {"message_id": "", "instruction": "", "tone": "professional"},
            },
            confidence=0.9,
        )

    meeting_notes_request = extract_meeting_notes_request(message)
    if meeting_notes_request is not None:
        return OfficeRouteEnvelope("office.meeting_notes_summary", arguments=meeting_notes_request, confidence=0.84)

    document_compose_request = extract_document_compose_request(message)
    if document_compose_request is not None:
        return OfficeRouteEnvelope("office.compose_document", arguments=document_compose_request, confidence=0.84)

    drive_summary_request = extract_drive_summary_request(message)
    calendar_agenda_request = extract_calendar_agenda_request(message)
    meeting_prep_request = extract_meeting_prep_request(message)
    if drive_summary_request is not None and (calendar_agenda_request is not None or meeting_prep_request is not None):
        return OfficeRouteEnvelope(
            "office.composite.drive_calendar_meeting_prep",
            arguments={
                "drive_request": drive_summary_request,
                "calendar_request": calendar_agenda_request or {},
                "meeting_prep_request": meeting_prep_request or {},
            },
            confidence=0.9,
        )

    if calendar_agenda_request is not None:
        return OfficeRouteEnvelope("office.calendar_agenda", arguments=calendar_agenda_request, confidence=0.84)

    if meeting_prep_request is not None:
        return OfficeRouteEnvelope("office.meeting_prep", arguments=meeting_prep_request, confidence=0.84)

    if drive_summary_request is not None:
        return OfficeRouteEnvelope("office.drive_summary", arguments=drive_summary_request, confidence=0.84)

    if draft_request is not None:
        return OfficeRouteEnvelope("office.draft_reply", arguments=draft_request, confidence=0.86)

    email_stats_request = extract_email_stats_request(message)
    if email_stats_request is not None:
        return OfficeRouteEnvelope("office.email_stats_today", arguments=email_stats_request, confidence=0.86)

    if email_triage_request is not None:
        return OfficeRouteEnvelope("office.email_triage", arguments=email_triage_request, confidence=0.86)

    send_request = extract_send_email_request(message)
    if send_request is not None:
        return OfficeRouteEnvelope("office.send_email", arguments=send_request, confidence=0.86)

    return None
