from __future__ import annotations

import asyncio
from typing import Any

from ecosystem.observability.tracing import trace_span


async def maybe_handle_pending_office_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    office_module,
    context_scope: dict[str, Any],
    pending_send: dict[str, Any] | None,
    pending_calendar_event: dict[str, Any] | None,
    pending_reminder: dict[str, Any] | None,
    is_confirmation_only,
    event_emitter,
    looks_like_cancel_send,
    looks_like_confirm_send,
    looks_like_cancel_calendar_event,
    looks_like_confirm_calendar_event,
    looks_like_cancel_reminder,
    looks_like_confirm_reminder,
    office_result_content,
    finalize_office_turn,
    invoke_office_skill_with_fallback,
    execute_external_office_calendar_skill,
    execute_external_office_reminder_skill,
    allow_external_skill_repo: bool,
) -> dict[str, Any] | None:
    if pending_send and looks_like_cancel_send(message):
        office_detail = {
            "status": "cancelled",
            "detail": "Pending office email send was cancelled.",
            "pending_action": pending_send,
        }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(office_detail, mode="send_cancelled"),
            action="office_send_email_cancelled",
            office_detail=office_detail,
            pending_action={"control_mode": "office", "action": "send_email_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_send and looks_like_confirm_send(message, is_confirmation_only):
        with trace_span("office_send_email", label="Office Send Email"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_SEND_EMAIL",
                    "message": f"Sending confirmed office email to {pending_send.get('recipient')}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.send_email,
                recipient=str(pending_send.get("recipient") or ""),
                subject=str(pending_send.get("subject") or ""),
                body_text=str(pending_send.get("body_text") or ""),
                cc=list(pending_send.get("cc") or []),
                bcc=list(pending_send.get("bcc") or []),
                thread_id=str(pending_send.get("thread_id") or ""),
                confirmed=True,
                context_scope=context_scope,
                evidence_artifacts=[dict(item) for item in list(pending_send.get("evidence_artifacts") or []) if isinstance(item, dict)],
                timeout_seconds=20,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="send_confirmed"),
            action="office_send_email_confirmed",
            office_detail=payload,
            pending_action={"control_mode": "office", "action": "send_email_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_calendar_event and looks_like_cancel_calendar_event(message):
        office_detail = {
            "status": "cancelled",
            "detail": "Pending office calendar event creation was cancelled.",
            "pending_action": pending_calendar_event,
        }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(office_detail, mode="calendar_event_cancelled"),
            action="office_create_calendar_event_cancelled",
            office_detail=office_detail,
            pending_action={"control_mode": "office", "action": "create_calendar_event_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_calendar_event and looks_like_confirm_calendar_event(message, is_confirmation_only):
        with trace_span("office_create_calendar_event", label="Office Create Calendar Event"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_CREATE_CALENDAR_EVENT",
                    "message": f"Creating confirmed calendar event {pending_calendar_event.get('summary')}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_calendar_skill,
                route_endpoint="office.create_calendar_event",
                parameters={
                    "summary": str(pending_calendar_event.get("summary") or ""),
                    "start": str(pending_calendar_event.get("start") or ""),
                    "end": str(pending_calendar_event.get("end") or ""),
                    "description": str(pending_calendar_event.get("description") or ""),
                    "location": str(pending_calendar_event.get("location") or ""),
                    "attendees": list(pending_calendar_event.get("attendees") or []),
                    "calendar_id": str(pending_calendar_event.get("calendar_id") or "primary"),
                    "confirmed": True,
                    "context_scope": context_scope,
                    "evidence_artifacts": [
                        dict(item)
                        for item in list(pending_calendar_event.get("evidence_artifacts") or [])
                        if isinstance(item, dict)
                    ],
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.create_calendar_event,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="calendar_event_confirmed"),
            action="office_create_calendar_event_confirmed",
            office_detail=payload,
            pending_action={"control_mode": "office", "action": "create_calendar_event_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_reminder and looks_like_cancel_reminder(message):
        office_detail = {
            "status": "cancelled",
            "detail": "Pending office reminder was cancelled.",
            "pending_action": pending_reminder,
        }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(office_detail, mode="reminder_cancelled"),
            action="office_create_reminder_cancelled",
            office_detail=office_detail,
            pending_action={"control_mode": "office", "action": "create_reminder_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_reminder and looks_like_confirm_reminder(message, is_confirmation_only):
        with trace_span("office_create_reminder", label="Office Create Reminder"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_CREATE_REMINDER",
                    "message": f"Creating confirmed reminder {pending_reminder.get('title')}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_reminder_skill,
                route_endpoint="office.create_reminder",
                parameters={
                    "title": str(pending_reminder.get("title") or ""),
                    "due_at": str(pending_reminder.get("due_at") or ""),
                    "priority": str(pending_reminder.get("priority") or "normal"),
                    "source": str(pending_reminder.get("source") or "chat"),
                    "confirmed": True,
                    "context_scope": context_scope,
                    "evidence_artifacts": [
                        dict(item)
                        for item in list(pending_reminder.get("evidence_artifacts") or [])
                        if isinstance(item, dict)
                    ],
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.create_reminder,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="reminder_confirmed"),
            action="office_create_reminder_confirmed",
            office_detail=payload,
            pending_action={"control_mode": "office", "action": "create_reminder_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    return None