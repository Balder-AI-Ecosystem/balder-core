from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_context_scope(scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(scope or {})
    normalized = {
        "user_id": str(payload.get("user_id") or "").strip() or None,
        "account_id": str(payload.get("account_id") or "").strip() or "google_workspace:primary",
        "channel_id": str(payload.get("channel_id") or "").strip() or "office",
        "thread_id": str(payload.get("thread_id") or "").strip() or None,
        "session_id": str(payload.get("session_id") or "").strip() or None,
        "provider": str(payload.get("provider") or "").strip() or None,
    }
    return normalized


def build_artifact(
    *,
    artifact_id: str,
    artifact_type: str,
    source: str,
    title: str,
    summary: str,
    web_url: str = "",
    metadata: dict[str, Any] | None = None,
    scope: dict[str, Any] | None = None,
    occurred_at: str = "",
) -> dict[str, Any]:
    resolved_title = str(title or "").strip() or artifact_id or artifact_type
    resolved_url = str(web_url or "").strip()
    resolved_scope = normalize_context_scope(scope)
    citation_label = resolved_title
    if source:
        citation_label = f"{source}:{resolved_title}"
    return {
        "artifact_id": str(artifact_id or "").strip(),
        "artifact_type": str(artifact_type or "").strip(),
        "source": str(source or "").strip(),
        "title": resolved_title,
        "summary": str(summary or "").strip(),
        "web_url": resolved_url,
        "occurred_at": str(occurred_at or "").strip(),
        "scope": resolved_scope,
        "metadata": dict(metadata or {}),
        "citation": {
            "label": citation_label,
            "url": resolved_url,
        },
    }


def gmail_message_artifact(item: dict[str, Any], *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(item or {})
    return build_artifact(
        artifact_id=str(payload.get("id") or "").strip(),
        artifact_type="gmail_message",
        source="gmail",
        title=str(payload.get("subject") or "").strip() or "(No subject)",
        summary=str(payload.get("snippet") or "").strip(),
        web_url=str(payload.get("web_url") or "").strip(),
        occurred_at=str(payload.get("internal_date") or payload.get("date") or "").strip(),
        scope=scope,
        metadata={
            "thread_id": str(payload.get("thread_id") or "").strip(),
            "from": str(payload.get("from") or "").strip(),
            "to": str(payload.get("to") or "").strip(),
            "category": str(payload.get("category") or "").strip() or "unknown",
            "label_ids": list(payload.get("label_ids") or []),
            "priority_score": int(payload.get("priority_score") or 0),
            "attention_reasons": list(payload.get("attention_reasons") or []),
            "unread": bool(payload.get("unread")),
            "important": bool(payload.get("important")),
            "starred": bool(payload.get("starred")),
            "has_attachments": bool(payload.get("has_attachments")),
        },
    )


def drive_file_artifact(item: dict[str, Any], *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(item or {})
    category = str(payload.get("category") or "").strip() or "other"
    modified_time = str(payload.get("modified_time") or "").strip()
    summary = f"{category} file"
    if modified_time:
        summary = f"{summary} modified {modified_time}"
    return build_artifact(
        artifact_id=str(payload.get("id") or "").strip(),
        artifact_type="drive_file",
        source="google_drive",
        title=str(payload.get("name") or "").strip() or "(Unnamed file)",
        summary=summary,
        web_url=str(payload.get("web_view_link") or "").strip(),
        occurred_at=modified_time,
        scope=scope,
        metadata={
            "category": category,
            "mime_type": str(payload.get("mime_type") or "").strip(),
            "modified_time": modified_time,
        },
    )


def calendar_event_artifact(item: dict[str, Any], *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(item or {})
    start = str(payload.get("start") or "").strip()
    end = str(payload.get("end") or "").strip()
    description = str(payload.get("description") or "").strip()
    summary = description or f"Calendar event from {start or 'unknown'} to {end or 'unknown'}"
    return build_artifact(
        artifact_id=str(payload.get("id") or "").strip(),
        artifact_type="calendar_event",
        source="google_calendar",
        title=str(payload.get("summary") or "").strip() or "(Untitled event)",
        summary=summary,
        web_url=str(payload.get("html_link") or payload.get("meeting_link") or "").strip(),
        occurred_at=start,
        scope=scope,
        metadata={
            "start": start,
            "end": end,
            "location": str(payload.get("location") or "").strip(),
            "organizer": str(payload.get("organizer") or "").strip(),
            "all_day": bool(payload.get("all_day")),
            "attendee_count": int(payload.get("attendee_count") or 0),
            "attendee_emails": list(payload.get("attendee_emails") or []),
            "meeting_link": str(payload.get("meeting_link") or "").strip(),
            "status": str(payload.get("status") or "").strip(),
        },
    )


def calendar_event_draft_artifact(
    *,
    summary: str,
    start: str,
    end: str,
    location: str = "",
    attendees: list[str] | None = None,
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_summary = str(summary or "").strip() or "(Untitled event)"
    resolved_start = str(start or "").strip()
    resolved_end = str(end or "").strip()
    summary_text = f"Draft calendar event from {resolved_start or 'unknown'} to {resolved_end or 'unknown'}"
    return build_artifact(
        artifact_id=f"calendar_draft:{resolved_summary}:{resolved_start}",
        artifact_type="calendar_event_draft",
        source="office_assistant",
        title=resolved_summary,
        summary=summary_text,
        occurred_at=resolved_start,
        scope=scope,
        metadata={
            "start": resolved_start,
            "end": resolved_end,
            "location": str(location or "").strip(),
            "attendee_emails": [str(item).strip() for item in list(attendees or []) if str(item).strip()],
        },
    )


def reminder_artifact(item: dict[str, Any], *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(item or {})
    title = str(payload.get("title") or "").strip() or "(Untitled reminder)"
    due_at = str(payload.get("due_at") or "").strip()
    priority = str(payload.get("priority") or "").strip() or "normal"
    summary = f"Reminder due {due_at or 'unscheduled'}"
    if priority:
        summary = f"{summary} | priority={priority}"
    return build_artifact(
        artifact_id=str(payload.get("id") or f"reminder:{title}:{due_at}").strip(),
        artifact_type="office_reminder",
        source="office_assistant",
        title=title,
        summary=summary,
        occurred_at=due_at,
        scope=scope,
        metadata={
            "due_at": due_at,
            "priority": priority,
            "status": str(payload.get("status") or "").strip() or "open",
            "source": str(payload.get("source") or "").strip() or "chat",
        },
    )


def meeting_notes_artifact(item: dict[str, Any], *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(item or {})
    title = str(payload.get("title") or "").strip() or "Meeting notes"
    summary = str(payload.get("summary") or "").strip()
    return build_artifact(
        artifact_id=str(payload.get("id") or f"meeting_notes:{title}").strip(),
        artifact_type="meeting_notes_summary",
        source="office_assistant",
        title=title,
        summary=summary,
        scope=scope,
        metadata={
            "decision_count": int(payload.get("decision_count") or 0),
            "action_item_count": int(payload.get("action_item_count") or 0),
            "risk_count": int(payload.get("risk_count") or 0),
            "source": str(payload.get("source") or "").strip() or "chat",
        },
    )


def document_draft_artifact(item: dict[str, Any], *, scope: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = dict(item or {})
    title = str(payload.get("title") or "").strip() or "Office document draft"
    body_text = str(payload.get("body_text") or "").strip()
    return build_artifact(
        artifact_id=str(payload.get("id") or f"document_draft:{title}").strip(),
        artifact_type="office_document_draft",
        source="office_assistant",
        title=title,
        summary=body_text[:240],
        scope=scope,
        metadata={
            "document_type": str(payload.get("document_type") or "").strip() or "document",
            "audience": str(payload.get("audience") or "").strip(),
            "tone": str(payload.get("tone") or "").strip() or "professional",
            "word_count": int(payload.get("word_count") or 0),
            "source": str(payload.get("source") or "").strip() or "chat",
        },
    )


def email_draft_artifact(
    *,
    recipient: str,
    subject: str,
    body_text: str,
    thread_id: str = "",
    scope: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_recipient = str(recipient or "").strip()
    resolved_subject = str(subject or "").strip() or "(No subject)"
    resolved_body_text = str(body_text or "").strip()
    summary = f"Draft email to {resolved_recipient or 'unknown recipient'}"
    if resolved_body_text:
        summary = f"{summary}: {resolved_body_text[:160]}"
    return build_artifact(
        artifact_id=f"draft:{resolved_recipient}:{resolved_subject}",
        artifact_type="email_draft",
        source="office_assistant",
        title=resolved_subject,
        summary=summary,
        scope=scope,
        metadata={
            "recipient": resolved_recipient,
            "thread_id": str(thread_id or "").strip(),
            "body_preview": resolved_body_text[:500],
        },
    )


def build_context_pack(
    *,
    workflow: str,
    status: str,
    summary: str,
    artifacts: list[dict[str, Any]] | None = None,
    scope: dict[str, Any] | None = None,
    recommendations: list[str] | None = None,
) -> dict[str, Any]:
    resolved_scope = normalize_context_scope(scope)
    resolved_artifacts = [dict(item) for item in list(artifacts or []) if isinstance(item, dict)]
    counts_by_type: dict[str, int] = {}
    counts_by_source: dict[str, int] = {}
    for item in resolved_artifacts:
        artifact_type = str(item.get("artifact_type") or "unknown").strip() or "unknown"
        source = str(item.get("source") or "unknown").strip() or "unknown"
        counts_by_type[artifact_type] = int(counts_by_type.get(artifact_type) or 0) + 1
        counts_by_source[source] = int(counts_by_source.get(source) or 0) + 1
    citations = [
        {
            "artifact_id": str(item.get("artifact_id") or "").strip(),
            "artifact_type": str(item.get("artifact_type") or "").strip(),
            "label": str(dict(item.get("citation") or {}).get("label") or "").strip(),
            "url": str(dict(item.get("citation") or {}).get("url") or "").strip(),
        }
        for item in resolved_artifacts[:5]
    ]
    return {
        "workflow": str(workflow or "").strip(),
        "status": str(status or "").strip(),
        "summary": str(summary or "").strip(),
        "generated_at": _utc_now(),
        "scope": resolved_scope,
        "artifact_count": len(resolved_artifacts),
        "counts_by_type": counts_by_type,
        "counts_by_source": counts_by_source,
        "artifacts": resolved_artifacts,
        "citations": citations,
        "recommendations": [str(item).strip() for item in list(recommendations or []) if str(item).strip()],
    }
