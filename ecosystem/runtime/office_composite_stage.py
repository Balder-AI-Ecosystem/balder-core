from __future__ import annotations

import asyncio

from typing import Any


async def maybe_handle_office_composite_route(
    *,
    route,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    office_module,
    latest_office_action: dict[str, Any] | None,
    context_scope: dict[str, Any],
    allow_external_skill_repo: bool,
    event_emitter,
    trace_span,
    invoke_office_skill_with_fallback,
    execute_external_office_mail_skill,
    execute_external_office_calendar_skill,
    office_result_content,
    finalize_office_turn,
):
    if route.endpoint == "office.composite.email_triage_draft_reply":
        triage_request = dict(route.arguments.get("triage_request") or {"query": "in:inbox newer_than:1d", "max_results": 5})
        with trace_span("office_email_triage", label="Office Email Triage Composite"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_EMAIL_TRIAGE",
                    "message": f"Preparing office inbox triage for query {triage_request['query']}.",
                },
            )
            triage_payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_mail_skill,
                route_endpoint="office.email_triage",
                parameters={
                    "query": str(triage_request.get("query") or ""),
                    "max_results": int(triage_request.get("max_results") or 5),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.email_triage,
            )
        selected_item = None
        for item in list(triage_payload.get("items") or []):
            if isinstance(item, dict) and str(item.get("id") or "").strip():
                selected_item = dict(item)
                if bool(item.get("needs_attention")) or str(item.get("category") or "").strip().lower() in {"action", "primary", "important"}:
                    break
        composite_payload: dict[str, Any] = {"status": str(triage_payload.get("status") or "completed"), "email_triage": triage_payload}
        pending_action = None
        recommendations: list[str] = []
        if selected_item is not None:
            draft_request = dict(route.arguments.get("draft_request") or {})
            draft_message_id = str(selected_item.get("id") or selected_item.get("message_id") or "").strip()
            with trace_span("office_draft_reply", label="Office Draft Reply Composite"):
                event_emitter(
                    "progress",
                    {
                        "step": "OFFICE_DRAFT_REPLY",
                        "message": f"Drafting office reply for message {draft_message_id}.",
                    },
                )
                draft_payload = await invoke_office_skill_with_fallback(
                    allow_external_skill_repo=allow_external_skill_repo,
                    external_runner=execute_external_office_mail_skill,
                    route_endpoint="office.draft_reply",
                    parameters={
                        "message_id": draft_message_id,
                        "instruction": str(draft_request.get("instruction") or ""),
                        "tone": str(draft_request.get("tone") or "professional"),
                        "context_scope": context_scope,
                        "timeout_seconds": 20,
                    },
                    session_id=session_id,
                    local_callable=office_module.draft_reply,
                )
            composite_payload["draft_reply"] = draft_payload
            composite_payload["selected_item"] = selected_item
            if str(draft_payload.get("status") or "") == "completed":
                draft = dict(draft_payload.get("draft") or {})
                pending_action = {
                    "control_mode": "office",
                    "action": "send_email_confirmation",
                    "status": "pending",
                    "summary": f"Send drafted reply to {draft.get('recipient') or 'unknown recipient'}",
                    "recipient": draft.get("recipient") or "",
                    "subject": draft.get("subject") or "",
                    "body_text": draft.get("body_text") or "",
                    "thread_id": draft.get("thread_id") or "",
                    "message_id": draft_payload.get("message_id") or "",
                    "cc": [],
                    "bcc": [],
                    "evidence_artifacts": [dict(item) for item in list(draft_payload.get("artifacts") or []) if isinstance(item, dict)],
                }
                recommendations.append("Neu dong y voi ban nhap, hay nhan `xac nhan gui mail`.")
            else:
                recommendations.append(str(draft_payload.get("detail") or "Khong the soan draft reply luc nay.").strip())
        else:
            recommendations.append("Khong tim thay email phu hop de soan reply tu ket qua triage.")
        composite_payload["recommendations"] = recommendations
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(composite_payload, mode="composite_office"),
            action="office_email_triage_draft_reply",
            office_detail=composite_payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.composite.drive_calendar_meeting_prep":
        drive_request = dict(route.arguments.get("drive_request") or {"query": "", "page_size": 5, "modified_within_days": 7})
        calendar_request = dict(route.arguments.get("calendar_request") or {"calendar_id": "primary", "days_ahead": 2, "max_results": 5})
        with trace_span("office_drive_summary", label="Office Drive Summary Composite"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_DRIVE_SUMMARY",
                    "message": "Preparing report/document summary from chat request.",
                },
            )
            drive_payload = await asyncio.to_thread(
                office_module.drive_summary,
                query=str(drive_request.get("query") or ""),
                page_size=int(drive_request.get("page_size") or 5),
                modified_within_days=int(drive_request.get("modified_within_days") or 7),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        with trace_span("office_calendar_agenda", label="Office Calendar Agenda Composite"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_CALENDAR_AGENDA",
                    "message": "Preparing office calendar agenda from chat request.",
                },
            )
            calendar_payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_calendar_skill,
                route_endpoint="office.calendar_agenda",
                parameters={
                    "calendar_id": str(calendar_request.get("calendar_id") or "primary"),
                    "days_ahead": int(calendar_request.get("days_ahead") or 1),
                    "max_results": int(calendar_request.get("max_results") or 5),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.calendar_agenda,
            )
        composite_payload = {
            "drive_summary": drive_payload,
            "calendar_agenda": calendar_payload,
            "status": "completed",
        }
        recommendations: list[str] = []
        meeting_prep_payload = None
        if str(calendar_payload.get("status") or "") == "completed" and int(calendar_payload.get("event_count") or 0) > 0:
            top_event = next((dict(item) for item in list(calendar_payload.get("items") or []) if isinstance(item, dict)), {})
            with trace_span("office_meeting_prep", label="Office Meeting Prep Composite"):
                event_emitter(
                    "progress",
                    {
                        "step": "OFFICE_MEETING_PREP",
                        "message": "Preparing meeting prep from chat request.",
                    },
                )
                meeting_prep_payload = await invoke_office_skill_with_fallback(
                    allow_external_skill_repo=allow_external_skill_repo,
                    external_runner=execute_external_office_calendar_skill,
                    route_endpoint="office.meeting_prep",
                    parameters={
                        "event_id": str(top_event.get("id") or ""),
                        "calendar_id": str(calendar_request.get("calendar_id") or "primary"),
                        "days_ahead": int(calendar_request.get("days_ahead") or 7),
                        "context_scope": context_scope,
                        "timeout_seconds": 20,
                    },
                    session_id=session_id,
                    local_callable=office_module.meeting_prep,
                )
            composite_payload["meeting_prep"] = meeting_prep_payload
        elif str(calendar_payload.get("status") or "") != "completed":
            recommendations.append(str(calendar_payload.get("detail") or "Calendar workflow dang bi block.").strip())
            recommendations.append("Neu can meeting brief day du, hay auth Google Calendar roi chay lai.")
        else:
            recommendations.append("Khong tim thay cuoc hop phu hop trong khung thoi gian yeu cau.")
        if str(drive_payload.get("status") or "") != "completed":
            recommendations.append(str(drive_payload.get("detail") or "Drive workflow dang bi block.").strip())
        if not recommendations and isinstance(meeting_prep_payload, dict):
            recommendations.extend([str(item).strip() for item in list(meeting_prep_payload.get("checklist") or []) if str(item).strip()][:3])
        composite_payload["recommendations"] = recommendations
        statuses = [str(drive_payload.get("status") or ""), str(calendar_payload.get("status") or "")]
        if isinstance(meeting_prep_payload, dict):
            statuses.append(str(meeting_prep_payload.get("status") or ""))
        composite_payload["status"] = "partial" if any(status in {"blocked", "failed", "partial"} for status in statuses) else "completed"
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(composite_payload, mode="composite_office"),
            action="office_drive_calendar_meeting_prep",
            office_detail=composite_payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    return None