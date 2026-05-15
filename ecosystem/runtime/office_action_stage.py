from __future__ import annotations

from typing import Any


async def maybe_handle_office_action_route(
    *,
    route,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    settings,
    office_module,
    latest_office_action: dict[str, Any] | None,
    context_scope: dict[str, Any],
    allow_external_skill_repo: bool,
    event_emitter,
    trace_span,
    execute_browser_open_url_async,
    invoke_office_skill_with_fallback,
    execute_external_office_mail_skill,
    office_result_content,
    finalize_office_turn,
    select_office_item,
    format_office_item_detail,
):
    if route.endpoint == "office.open_email_ui":
        open_request = dict(route.arguments)
        with trace_span("office_open_email_ui", label="Office Open Email UI"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_ASSISTANT",
                    "message": "Opening Gmail inbox directly.",
                },
            )
            tool_result = await execute_browser_open_url_async(
                str(open_request.get("url") or "https://mail.google.com/mail/u/0/#inbox"),
                timeout_seconds=20,
                state_dir=settings.state_dir,
                outputs_dir=settings.outputs_dir,
            )
        payload = {
            "status": str(tool_result.get("status") or "failed"),
            "detail": str(tool_result.get("detail") or "Open email request failed."),
            "label": str(open_request.get("label") or "Gmail inbox"),
            "url": str(open_request.get("url") or "https://mail.google.com/mail/u/0/#inbox"),
            "tool_result": tool_result,
        }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="open_email_ui"),
            action="office_open_email_ui",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.compose_email_ui":
        compose_request = dict(route.arguments)
        with trace_span("office_compose_email_ui", label="Office Compose Email UI"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_ASSISTANT",
                    "message": "Opening Gmail compose directly.",
                },
            )
            tool_result = await execute_browser_open_url_async(
                str(compose_request.get("url") or "https://mail.google.com/mail/u/0/?tf=cm&fs=1"),
                timeout_seconds=20,
                state_dir=settings.state_dir,
                outputs_dir=settings.outputs_dir,
            )
        payload = {
            "status": str(tool_result.get("status") or "failed"),
            "detail": str(tool_result.get("detail") or "Compose email request failed."),
            "label": str(compose_request.get("label") or "Gmail compose"),
            "url": str(compose_request.get("url") or "https://mail.google.com/mail/u/0/?tf=cm&fs=1"),
            "recipient": str(compose_request.get("recipient") or ""),
            "subject": str(compose_request.get("subject") or ""),
            "body_text": str(compose_request.get("body_text") or ""),
            "tool_result": tool_result,
        }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="compose_email_ui"),
            action="office_compose_email_ui",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.followup.draft_reply":
        selected = select_office_item(latest_office_action, message, kind="email")
        if selected is not None:
            _, selected_item = selected
            message_id = str(selected_item.get("id") or selected_item.get("message_id") or "").strip()
            if message_id:
                with trace_span("office_draft_reply", label="Office Draft Reply Follow-up"):
                    event_emitter(
                        "progress",
                        {
                            "step": "OFFICE_DRAFT_REPLY",
                            "message": f"Drafting office reply from previous context for message {message_id}.",
                        },
                    )
                    payload = await invoke_office_skill_with_fallback(
                        allow_external_skill_repo=allow_external_skill_repo,
                        external_runner=execute_external_office_mail_skill,
                        route_endpoint="office.draft_reply",
                        parameters={
                            "message_id": message_id,
                            "instruction": "",
                            "tone": "professional",
                            "context_scope": context_scope,
                            "timeout_seconds": 20,
                        },
                        session_id=session_id,
                        local_callable=office_module.draft_reply,
                    )
                pending_action = None
                if str(payload.get("status") or "") == "completed":
                    draft = dict(payload.get("draft") or {})
                    pending_action = {
                        "control_mode": "office",
                        "action": "send_email_confirmation",
                        "status": "pending",
                        "summary": f"Send drafted reply to {draft.get('recipient') or 'unknown recipient'}",
                        "recipient": draft.get("recipient") or "",
                        "subject": draft.get("subject") or "",
                        "body_text": draft.get("body_text") or "",
                        "thread_id": draft.get("thread_id") or "",
                        "message_id": payload.get("message_id") or "",
                        "cc": [],
                        "bcc": [],
                        "evidence_artifacts": [
                            dict(item) for item in list(payload.get("artifacts") or []) if isinstance(item, dict)
                        ],
                    }
                payload = dict(payload)
                payload["source_action"] = str(
                    latest_office_action.get("workflow") or latest_office_action.get("action") or ""
                )
                payload["selected_item"] = selected_item
                return finalize_office_turn(
                    history=history,
                    kb=kb,
                    memory_module=memory_module,
                    message=message,
                    session_id=session_id,
                    turn_note=turn_note,
                    content=office_result_content(payload, mode="draft_reply"),
                    action="office_draft_reply",
                    office_detail=payload,
                    pending_action=pending_action,
                    event_emitter=event_emitter,
                )

    if route.endpoint == "office.followup.detail":
        selected = select_office_item(latest_office_action, message)
        if selected is not None:
            selected_index, selected_item = selected
            source_action = str(latest_office_action.get("workflow") or latest_office_action.get("action") or "")
            payload = {
                "status": "completed",
                "source_action": source_action,
                "selected_index": selected_index,
                "selected_item": selected_item,
                "detail": format_office_item_detail(selected_item, index=selected_index, source_action=source_action),
            }
            return finalize_office_turn(
                history=history,
                kb=kb,
                memory_module=memory_module,
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                content=office_result_content(payload, mode="followup_detail"),
                action="office_followup_detail",
                office_detail=payload,
                pending_action=None,
                event_emitter=event_emitter,
            )

    if route.endpoint == "office.draft_reply":
        draft_request = dict(route.arguments)
        with trace_span("office_draft_reply", label="Office Draft Reply"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_DRAFT_REPLY",
                    "message": f"Drafting office reply for message {draft_request['message_id']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_mail_skill,
                route_endpoint="office.draft_reply",
                parameters={
                    "message_id": str(draft_request.get("message_id") or ""),
                    "instruction": str(draft_request.get("instruction") or ""),
                    "tone": str(draft_request.get("tone") or "professional"),
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.draft_reply,
            )
        pending_action = None
        if str(payload.get("status") or "") == "completed":
            draft = dict(payload.get("draft") or {})
            pending_action = {
                "control_mode": "office",
                "action": "send_email_confirmation",
                "status": "pending",
                "summary": f"Send drafted reply to {draft.get('recipient') or 'unknown recipient'}",
                "recipient": draft.get("recipient") or "",
                "subject": draft.get("subject") or "",
                "body_text": draft.get("body_text") or "",
                "thread_id": draft.get("thread_id") or "",
                "message_id": payload.get("message_id") or "",
                "cc": [],
                "bcc": [],
                "evidence_artifacts": [dict(item) for item in list(payload.get("artifacts") or []) if isinstance(item, dict)],
            }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="draft_reply"),
            action="office_draft_reply",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    if route.endpoint == "office.send_email":
        send_request = dict(route.arguments)
        with trace_span("office_send_email", label="Office Send Email"):
            event_emitter(
                "progress",
                {
                    "step": "OFFICE_SEND_EMAIL",
                    "message": f"Preparing office email preview for {send_request['recipient']}.",
                },
            )
            payload = await invoke_office_skill_with_fallback(
                allow_external_skill_repo=allow_external_skill_repo,
                external_runner=execute_external_office_mail_skill,
                route_endpoint="office.send_email",
                parameters={
                    "recipient": str(send_request.get("recipient") or ""),
                    "subject": str(send_request.get("subject") or ""),
                    "body_text": str(send_request.get("body_text") or ""),
                    "confirmed": False,
                    "context_scope": context_scope,
                    "timeout_seconds": 20,
                },
                session_id=session_id,
                local_callable=office_module.send_email,
            )
        pending_action = None
        if str(payload.get("status") or "") == "needs_confirmation":
            pending_action = {
                "control_mode": "office",
                "action": "send_email_confirmation",
                "status": "pending",
                "summary": f"Send email to {payload.get('recipient') or 'unknown recipient'}",
                "recipient": payload.get("recipient") or "",
                "subject": payload.get("subject") or "",
                "body_text": send_request.get("body_text") or "",
                "thread_id": payload.get("thread_id") or "",
                "cc": payload.get("cc") or [],
                "bcc": payload.get("bcc") or [],
                "evidence_artifacts": [dict(item) for item in list(payload.get("artifacts") or []) if isinstance(item, dict)],
            }
        return finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=office_result_content(payload, mode="send_preview"),
            action="office_send_email",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    return None