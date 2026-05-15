from __future__ import annotations

import asyncio
from typing import Any


async def maybe_handle_office_skill_route(
    *,
    route,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    office_module,
    context_scope: dict[str, Any],
    allow_external_skill_repo: bool,
    event_emitter,
    trace_span,
    invoke_office_skill_with_fallback,
    execute_external_office_mail_skill,
    execute_external_office_calendar_skill,
    execute_external_office_reminder_skill,
    execute_external_office_docs_skill,
    office_result_content,
    finalize_office_turn,
):
    if route.endpoint == "office.create_calendar_event":
        create_calendar_request = dict(route.arguments)
        with trace_span("office_create_calendar_event", label="Office Create Calendar Event"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_CREATE_CALENDAR_EVENT",
                    "message": f"Preparing calendar event preview for {create_calendar_request['summary']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_calendar_skill,
                route_endpoint="office.create_calendar_event",
                parameters={
                    "summary": str(create_calendar_request.get("summary") or ""),
                    "start": str(create_calendar_request.get("start") or ""),
                    "end": str(create_calendar_request.get("end") or ""),
                    "description": str(create_calendar_request.get("description") or ""),
                    "location": str(create_calendar_request.get("location") or ""),
                    "attendees": list(create_calendar_request.get("attendees") or []),
                    "calendar_id": str(create_calendar_request.get("calendar_id") or "primary"),
                    "confirmed": False,
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.create_calendar_event,
            )
        pending_action = None
        if str(payload.get("status") or "") == "needs_confirmation":
            pending_action = {
                "control_mode": "office",
                "action": "create_calendar_event_confirmation",
                "status": "pending",
                "summary": f"Create calendar event {payload.get('summary') or 'untitled event'}",
                "calendar_id": payload.get("calendar_id") or "primary",
                "event_summary": payload.get("summary") or "",
                "summary": payload.get("summary") or "",
                "start": payload.get("start") or "",
                "end": payload.get("end") or "",
                "description": payload.get("description") or "",
                "location": payload.get("location") or "",
                "attendees": payload.get("attendees") or [],
                "evidence_artifacts": [dict(item) for item in list(payload.get("artifacts") or []) if isinstance(item, dict)],
            }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="calendar_event_preview"),
            action="office_create_calendar_event",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.create_reminder":
        reminder_request = dict(route.arguments)
        with trace_span("office_create_reminder", label="Office Create Reminder"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_CREATE_REMINDER",
                    "message": f"Preparing reminder preview for {reminder_request['title']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_reminder_skill,
                route_endpoint="office.create_reminder",
                parameters={
                    "title": str(reminder_request.get("title") or ""),
                    "due_at": str(reminder_request.get("due_at") or ""),
                    "priority": str(reminder_request.get("priority") or "normal"),
                    "source": str(reminder_request.get("source") or "chat"),
                    "confirmed": False,
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.create_reminder,
            )
        pending_action = None
        if str(payload.get("status") or "") == "needs_confirmation":
            pending_action = {
                "control_mode": "office",
                "action": "create_reminder_confirmation",
                "status": "pending",
                "summary": f"Create reminder {payload.get('title') or 'untitled reminder'}",
                "title": payload.get("title") or "",
                "due_at": payload.get("due_at") or "",
                "priority": payload.get("priority") or "normal",
                "source": payload.get("source") or "chat",
                "evidence_artifacts": [dict(item) for item in list(payload.get("artifacts") or []) if isinstance(item, dict)],
            }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="reminder_preview"),
            action="office_create_reminder",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.daily_brief":
        with trace_span("office_daily_brief", label="Office Daily Brief"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_DAILY_BRIEF",
                    "message": "Preparing office daily brief from chat request.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.daily_brief,
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="daily_brief"),
            action="office_daily_brief",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.email_stats_today":
        email_stats_request = dict(route.arguments)
        with trace_span("office_email_stats_today", label="Office Email Stats Today"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_EMAIL_STATS",
                    "message": f"Preparing office email stats for query {email_stats_request['query']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_mail_skill,
                route_endpoint="office.email_stats_today",
                parameters={
                    "query": str(email_stats_request.get("query") or ""),
                    "max_results": int(email_stats_request.get("max_results") or 25),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.email_stats_today,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="email_stats_today"),
            action="office_email_stats_today",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.email_triage":
        email_triage_request = dict(route.arguments)
        with trace_span("office_email_triage", label="Office Email Triage"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_EMAIL_TRIAGE",
                    "message": f"Preparing office inbox triage for query {email_triage_request['query']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_mail_skill,
                route_endpoint="office.email_triage",
                parameters={
                    "query": str(email_triage_request.get("query") or ""),
                    "max_results": int(email_triage_request.get("max_results") or 5),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.email_triage,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="email_triage"),
            action="office_email_triage",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.calendar_agenda":
        calendar_agenda_request = dict(route.arguments)
        with trace_span("office_calendar_agenda", label="Office Calendar Agenda"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_CALENDAR_AGENDA",
                    "message": "Preparing office calendar agenda from chat request.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_calendar_skill,
                route_endpoint="office.calendar_agenda",
                parameters={
                    "calendar_id": str(calendar_agenda_request.get("calendar_id") or "primary"),
                    "days_ahead": int(calendar_agenda_request.get("days_ahead") or 1),
                    "max_results": int(calendar_agenda_request.get("max_results") or 5),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.calendar_agenda,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="calendar_agenda"),
            action="office_calendar_agenda",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.meeting_notes_summary":
        meeting_notes_request = dict(route.arguments)
        with trace_span("office_meeting_notes_summary", label="Office Meeting Notes Summary"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_MEETING_NOTES_SUMMARY",
                    "message": f"Summarizing meeting notes for {meeting_notes_request['title']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_docs_skill,
                route_endpoint="office.meeting_notes_summary",
                parameters={
                    "title": str(meeting_notes_request.get("title") or ""),
                    "transcript": str(meeting_notes_request.get("transcript") or ""),
                    "source": str(meeting_notes_request.get("source") or "chat"),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.meeting_notes_summary,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="meeting_notes_summary"),
            action="office_meeting_notes_summary",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.compose_document":
        document_compose_request = dict(route.arguments)
        with trace_span("office_compose_document", label="Office Compose Document"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_COMPOSE_DOCUMENT",
                    "message": f"Composing document draft for {document_compose_request['title']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_docs_skill,
                route_endpoint="office.compose_document",
                parameters={
                    "title": str(document_compose_request.get("title") or ""),
                    "brief": str(document_compose_request.get("brief") or ""),
                    "document_type": str(document_compose_request.get("document_type") or "document"),
                    "audience": str(document_compose_request.get("audience") or ""),
                    "tone": str(document_compose_request.get("tone") or "professional"),
                    "source": str(document_compose_request.get("source") or "chat"),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.compose_document,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="compose_document"),
            action="office_compose_document",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.meeting_prep":
        meeting_prep_request = dict(route.arguments)
        with trace_span("office_meeting_prep", label="Office Meeting Prep"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_MEETING_PREP",
                    "message": "Preparing meeting prep from chat request.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_calendar_skill,
                route_endpoint="office.meeting_prep",
                parameters={
                    "event_id": str(meeting_prep_request.get("event_id") or ""),
                    "calendar_id": str(meeting_prep_request.get("calendar_id") or "primary"),
                    "days_ahead": int(meeting_prep_request.get("days_ahead") or 7),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.meeting_prep,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="meeting_prep"),
            action="office_meeting_prep",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.drive_summary":
        drive_summary_request = dict(route.arguments)
        with trace_span("office_drive_summary", label="Office Drive Summary"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_DRIVE_SUMMARY",
                    "message": "Preparing report/document summary from chat request.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.drive_summary,
                query=str(drive_summary_request.get("query") or ""),
                page_size=int(drive_summary_request.get("page_size") or 5),
                modified_within_days=int(drive_summary_request.get("modified_within_days") or 7),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="drive_summary"),
            action="office_drive_summary",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    return None