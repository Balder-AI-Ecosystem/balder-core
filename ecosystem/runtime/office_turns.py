from __future__ import annotations

import asyncio
import re
import unicodedata
from types import SimpleNamespace
from uuid import uuid4
from urllib.parse import urlencode
from typing import Any

from ecosystem.domains.action_router import record_routing_outcome
from ecosystem.kernel.intent import IntentDecision
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_span
from ecosystem.runtime.belief_calibration import record_belief_calibration_event
from ecosystem.kernel.execution_handoff import execute_browser_open_url_async
from ecosystem.domains.office import OfficeAssistantModule
from ecosystem.domains.office.context import normalize_context_scope
from ecosystem.contracts import TaskRequest
from ecosystem.runtime.office_composite_stage import maybe_handle_office_composite_route
from ecosystem.runtime.office_pending_stage import maybe_handle_pending_office_turn
from ecosystem.runtime.office_route_stage import resolve_office_route, resolve_office_route_with_compat_fallback
from ecosystem.runtime.office_action_stage import maybe_handle_office_action_route
from ecosystem.runtime.office_skill_stage import maybe_handle_office_skill_route
from ecosystem.runtime.belief_policy import evaluate_belief_policy, summarize_belief_policy_analytics
from ecosystem.runtime.belief_reliability import belief_reliability
from ecosystem.runtime.belief_state import build_belief_summary, extend_belief_summary
from ecosystem.skills import SkillRepoRegistry, load_local_plugin_skill
from ecosystem.runtime.office_route_contract import OfficeRouteEnvelope, plan_office_route


_SEND_PREFIX_PATTERNS = (
    "gui mail den ",
    "gui email den ",
    "send mail to ",
    "send email to ",
)
_DRAFT_PREFIX_PATTERNS = (
    "soan tra loi mail ",
    "soan tra loi email ",
    "draft reply ",
    "reply mail ",
    "reply email ",
)
_CONFIRM_SEND_PATTERNS = (
    "xac nhan gui mail",
    "xac nhan gui email",
    "xac nhan gui email nay",
    "xac nhan gui mail nay",
    "gui mail di",
    "gui email di",
    "ok gui mail",
    "ok gui email",
    "ok gui di",
    "dong y gui mail",
    "dong y gui email",
    "gui mail luon",
    "gui email luon",
    "send email now",
    "send mail now",
)
_CANCEL_SEND_PATTERNS = (
    "huy gui mail",
    "huy gui email",
    "huy email nay",
    "huy mail nay",
    "khong gui mail nua",
    "khong gui email nua",
    "khong gui nua",
    "thoi khong gui nua",
    "dung gui nua",
    "cancel send email",
    "cancel email",
)
_CONFIRM_CALENDAR_PATTERNS = (
    "xac nhan tao lich",
    "xac nhan them lich",
    "tao lich di",
    "them lich di",
    "ok tao lich",
    "ok them lich",
    "create calendar event now",
    "create event now",
)
_CANCEL_CALENDAR_PATTERNS = (
    "huy tao lich",
    "huy them lich",
    "khong tao lich nua",
    "khong them lich nua",
    "cancel calendar event",
    "cancel event",
)
_CONFIRM_REMINDER_PATTERNS = (
    "xac nhan nhac",
    "xac nhan reminder",
    "tao nhac di",
    "luu nhac di",
    "ok nhac",
    "ok reminder",
    "save reminder",
)
_CANCEL_REMINDER_PATTERNS = (
    "huy nhac",
    "huy reminder",
    "khong nhac nua",
    "khong luu nhac nua",
    "cancel reminder",
)
_EMAIL_PATTERN = re.compile(r"(?P<email>[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})", re.IGNORECASE)
_SUBJECT_MARKER_PATTERN = re.compile(r"\b(?:tieu de|tiêu đề|subject)\b(?:\s+(?:la|là))?\s*[:\-]?", re.IGNORECASE)
_BODY_MARKER_PATTERN = re.compile(
    r"\b(?:noi dung|nội dung|body|instruction|rang|rằng)\b(?:\s+(?:la|là))?\s*[:\-]?",
    re.IGNORECASE,
)
_TONE_MARKER_PATTERN = re.compile(r"\b(?:tone|giong|giọng)\b(?:\s+(?:la|là))?\s*[:\-]?", re.IGNORECASE)
_DRAFT_MESSAGE_ID_PATTERN = re.compile(
    r"\b(?:mail|email|thu|tin)(?:\s+(?:id|nay))?\s+(?P<message_id>[A-Za-z0-9._:\-]+)\b",
    re.IGNORECASE,
)
_FILLER_LEAD_PATTERN = re.compile(r"^(?:la|là|voi|với|va|và|rang|rằng)\s+", re.IGNORECASE)
_FILLER_TRAIL_PATTERN = re.compile(r"\s+(?:voi|với|va|và|rang|rằng)$", re.IGNORECASE)
_SEND_INTENT_TOKENS = ("gui", "send", "soan", "viet", "draft", "nhan")
_DRAFT_INTENT_PHRASES = (
    "soan tra loi",
    "tra loi mail",
    "tra loi email",
    "reply mail",
    "reply email",
    "draft reply",
    "viet tra loi",
)
_DAILY_BRIEF_PHRASES = (
    "daily brief",
    "brief hom nay",
    "tom tat cong viec hom nay",
    "tong hop cong viec hom nay",
    "tom tat hom nay",
)
_EMAIL_TRIAGE_HINTS = (
    "kiem tra email",
    "xem email",
    "tom tat email",
    "email quan trong",
    "hop thu",
    "inbox",
    "phan loai email",
)
_EMAIL_OPEN_UI_HINTS = (
    "mo email",
    "mở email",
    "mo gmail",
    "mở gmail",
    "mo hop thu",
    "mở hộp thư",
    "mo inbox",
    "open email",
    "open gmail",
    "open inbox",
    "vao gmail",
    "vào gmail",
)
_EMAIL_COMPOSE_UI_HINTS = (
    "viet email",
    "viết email",
    "soan email",
    "soạn email",
    "viet mail",
    "viết mail",
    "soan mail",
    "soạn mail",
    "compose email",
    "draft email",
    "new email",
)
_EMAIL_STATS_HINTS = (
    "thong ke email",
    "bao nhieu email",
    "email hom nay",
    "mail hom nay",
    "email trong ngay",
    "mail trong ngay",
    "email today",
    "mail today",
)
_CALENDAR_AGENDA_HINTS = (
    "lich hom nay",
    "lich ngay mai",
    "xem lich",
    "agenda hom nay",
    "agenda ngay mai",
    "calendar hom nay",
    "calendar ngay mai",
    "lich tuan nay",
)
_CREATE_CALENDAR_HINTS = (
    "tao lich",
    "them lich",
    "dat lich",
    "len lich",
    "create calendar",
    "create event",
    "schedule meeting",
)
_REMINDER_HINTS = (
    "nhac toi",
    "nhac minh",
    "remind me",
    "reminder",
    "deadline",
    "han chot",
)
_MEETING_PREP_HINTS = (
    "chuan bi hop",
    "prep hop",
    "prep cuoc hop",
    "meeting prep",
)
_MEETING_NOTES_HINTS = (
    "tom tat bien ban hop",
    "tom tat meeting notes",
    "meeting notes",
    "bien ban hop",
    "meeting minutes",
)
_DOCUMENT_COMPOSE_HINTS = (
    "soan van ban",
    "soan thong bao",
    "soan proposal",
    "viet proposal",
    "tao proposal",
    "soan tai lieu",
    "viet tai lieu",
    "document composer",
)
_DRIVE_SUMMARY_HINTS = (
    "phan tich bao cao",
    "tom tat bao cao",
    "xem bao cao",
    "bao cao",
    "tai lieu",
    "drive",
    "document",
    "file",
)
_FOLLOWUP_DETAIL_HINTS = (
    "chi tiet",
    "xem ky",
    "noi ro",
    "mo rong",
    "detail",
    "more detail",
)
_FOLLOWUP_DRAFT_REPLY_HINTS = (
    "soan tra loi nguoi do",
    "tra loi nguoi do",
    "reply nguoi do",
    "soan tra loi email do",
    "soan tra loi mail do",
    "tra loi email do",
    "tra loi mail do",
    "reply that",
    "draft reply to that",
)
_EVENT_ID_PATTERN = re.compile(r"\b(?P<event_id>event[-:_a-z0-9]+)\b", re.IGNORECASE)
_COUNT_PATTERN = re.compile(r"\b(?P<count>\d{1,2})\s+(?:email|mail|thu|su kien|event)\b", re.IGNORECASE)
_ORDINAL_PATTERN = re.compile(
    r"\b(?:so|thu|muc|cai|item|email|mail|file|event|su kien)?\s*(?P<index>[1-9]\d?)\b",
    re.IGNORECASE,
)
_DATETIME_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+\-]\d{2}:\d{2})?")
_QUERY_DAYS_BACK_PATTERN = re.compile(r"\bnewer_than:(?P<days>\d+)d\b", re.IGNORECASE)
_QUERY_LABEL_FILTER_PATTERN = re.compile(r"\blabel:(?P<label>[A-Za-z0-9_\-]+)\b", re.IGNORECASE)


def _normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKD", str(text or ""))
    ascii_text = "".join(char for char in folded if not unicodedata.combining(char))
    return " ".join(ascii_text.strip().lower().split())


def _looks_like_benchmark_message(message: str) -> bool:
    normalized = _normalize(message)
    return normalized.startswith("benchmark_mode:")


def _clean_value(text: str) -> str:
    value = str(text or "").strip(" :-\n\t")
    while value:
        cleaned = _FILLER_LEAD_PATTERN.sub("", value).strip(" :-\n\t")
        if cleaned == value:
            break
        value = cleaned
    while value:
        cleaned = _FILLER_TRAIL_PATTERN.sub("", value).strip(" :-\n\t")
        if cleaned == value:
            break
        value = cleaned
    return value


def _office_context_scope(session_id: str | None) -> dict[str, Any]:
    raw = str(session_id or "").strip()
    if not raw:
        return normalize_context_scope(None)
    channel_id = "chat"
    provider = "chat"
    user_id = None
    thread_id = None
    if ":" in raw:
        parts = raw.split(":")
        provider = str(parts[0] or "").strip() or "chat"
        channel_id = provider
        if len(parts) > 1:
            user_id = str(parts[1] or "").strip() or None
        if len(parts) > 2:
            thread_id = ":".join(str(item or "").strip() for item in parts[2:] if str(item or "").strip()) or None
    return normalize_context_scope(
        {
            "session_id": raw,
            "channel_id": channel_id,
            "provider": provider,
            "user_id": user_id,
            "thread_id": thread_id,
            "account_id": "google_workspace:primary",
        }
    )


_EXTERNAL_OFFICE_CAPABILITIES: dict[str, str] = {
    "office.email_stats_today": "office_mail.mail_stats",
    "office.email_triage": "office_mail.triage_inbox",
    "office.draft_reply": "office_mail.draft_reply",
    "office.send_email": "office_mail.send_test",
    "office.calendar_agenda": "office_calendar.calendar_agenda",
    "office.create_calendar_event": "office_calendar.create_calendar_event",
    "office.meeting_prep": "office_calendar.meeting_prep",
    "office.create_reminder": "office_reminder.create_reminder",
    "office.list_reminders": "office_reminder.list_reminders",
    "office.meeting_notes_summary": "office_docs.meeting_notes_summary",
    "office.compose_document": "office_docs.compose_document",
}

_EXTERNAL_OFFICE_RISK_CLASS: dict[str, str] = {
    "office_mail.send_test": "external_write",
    "office_calendar.create_calendar_event": "external_write",
    "office_reminder.create_reminder": "external_write",
}


def _external_office_capability(route_endpoint: str) -> str | None:
    return _EXTERNAL_OFFICE_CAPABILITIES.get(str(route_endpoint or "").strip())


def _external_office_mail_capability(route_endpoint: str) -> str | None:
    capability = _external_office_capability(route_endpoint)
    if capability and capability.startswith("office_mail."):
        return capability
    return None


def _external_office_calendar_capability(route_endpoint: str) -> str | None:
    capability = _external_office_capability(route_endpoint)
    if capability and capability.startswith("office_calendar."):
        return capability
    return None


def _external_office_reminder_capability(route_endpoint: str) -> str | None:
    capability = _external_office_capability(route_endpoint)
    if capability and capability.startswith("office_reminder."):
        return capability
    return None


def _external_office_docs_capability(route_endpoint: str) -> str | None:
    capability = _external_office_capability(route_endpoint)
    if capability and capability.startswith("office_docs."):
        return capability
    return None


def _payload_from_task_result(result) -> dict[str, Any]:
    payload = result.artifacts.get("result") if isinstance(result.artifacts, dict) else None
    if isinstance(payload, dict):
        return dict(payload)
    return {
        "status": result.status,
        "detail": result.detail,
        "failure_category": result.failure_category,
        "next_actions": list(result.next_actions or []),
    }


def _canonicalize_external_office_status(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"ok", "completed", "success"}:
        return "completed"
    if normalized in {"confirmation_required", "needs_confirmation", "awaiting_confirmation", "preview"}:
        return "needs_confirmation"
    if normalized in {"error", "failed", "blocked"}:
        return "failed"
    return normalized or "failed"


def _extract_days_back_from_query(query: str, *, default: int) -> int:
    match = _QUERY_DAYS_BACK_PATTERN.search(str(query or ""))
    if match is None:
        return default
    try:
        return max(1, int(match.group("days")))
    except (TypeError, ValueError):
        return default


def _extract_label_filter_from_query(query: str) -> str | None:
    raw = str(query or "")
    if "in:inbox" in raw.lower():
        return "INBOX"
    match = _QUERY_LABEL_FILTER_PATTERN.search(raw)
    if match is None:
        return None
    label = str(match.group("label") or "").strip()
    return label or None


def _translate_external_office_request(route_endpoint: str, parameters: dict[str, Any]) -> dict[str, Any]:
    payload = dict(parameters or {})
    if route_endpoint == "office.email_stats_today":
        return {
            "days_back": _extract_days_back_from_query(str(payload.get("query") or ""), default=7),
        }
    if route_endpoint == "office.email_triage":
        return {
            "max_emails": int(payload.get("max_results") or 20),
            "label_filter": _extract_label_filter_from_query(str(payload.get("query") or "")),
            "days_back": _extract_days_back_from_query(str(payload.get("query") or ""), default=3),
        }
    if route_endpoint == "office.draft_reply":
        return {
            "message_id": str(payload.get("message_id") or ""),
            "tone": str(payload.get("tone") or "professional"),
            "instructions": str(payload.get("instruction") or payload.get("instructions") or "").strip() or None,
            "dry_run": bool(payload.get("dry_run") or False),
        }
    if route_endpoint == "office.send_email":
        return {
            "to": str(payload.get("recipient") or payload.get("to") or ""),
            "subject": str(payload.get("subject") or ""),
            "body": str(payload.get("body_text") or payload.get("body") or ""),
            "dry_run": bool(payload.get("dry_run") or False),
            "confirmed": bool(payload.get("confirmed") or False),
            "confirmation_token": payload.get("confirmation_token"),
        }
    return payload


def _normalize_external_office_mail_payload(
    route_endpoint: str,
    payload: dict[str, Any],
    *,
    original_parameters: dict[str, Any],
) -> dict[str, Any]:
    normalized = dict(payload or {})
    if route_endpoint == "office.email_stats_today":
        top_senders = []
        for item in list(normalized.get("top_senders") or []):
            if not isinstance(item, dict):
                continue
            top_senders.append(
                {
                    "sender": str(item.get("email") or item.get("sender") or "unknown").strip(),
                    "count": int(item.get("count") or 0),
                }
            )
        labels_summary = dict(normalized.get("labels_summary") or {})
        return {
            "status": _canonicalize_external_office_status(normalized.get("status")),
            "message_count": int(normalized.get("total_received") or 0),
            "stats": {
                "unread_count": int(normalized.get("unread_count") or 0),
                "important_count": int(labels_summary.get("important") or labels_summary.get("primary") or 0),
                "attention_count": int(labels_summary.get("important") or labels_summary.get("primary") or 0),
                "attachment_count": 0,
            },
            "top_senders": top_senders,
            "labels_summary": labels_summary,
            "detail": str(normalized.get("detail") or "").strip() or None,
        }
    if route_endpoint == "office.email_triage":
        items = []
        attention_count = 0
        for item in list(normalized.get("emails") or []):
            if not isinstance(item, dict):
                continue
            priority = str(item.get("priority") or "normal").strip().lower() or "normal"
            needs_attention = priority == "high"
            if needs_attention:
                attention_count += 1
            category = "action" if needs_attention else "normal"
            items.append(
                {
                    "id": str(item.get("id") or ""),
                    "thread_id": str(item.get("thread_id") or item.get("id") or ""),
                    "subject": str(item.get("subject") or ""),
                    "from": str(item.get("from") or ""),
                    "date": str(item.get("date") or ""),
                    "snippet": str(item.get("snippet") or ""),
                    "category": category,
                    "needs_attention": needs_attention,
                    "label_ids": [str(value) for value in list(item.get("labels") or []) if str(value).strip()],
                    "priority": priority,
                }
            )
        return {
            "status": _canonicalize_external_office_status(normalized.get("status")),
            "message_count": int(normalized.get("total") or len(items)),
            "attention_count": attention_count,
            "items": items,
            "detail": str(normalized.get("summary") or normalized.get("detail") or "").strip() or None,
        }
    if route_endpoint == "office.draft_reply":
        recipient = str(normalized.get("original_from") or original_parameters.get("recipient") or "").strip()
        return {
            "status": _canonicalize_external_office_status(normalized.get("status")),
            "message_id": str(original_parameters.get("message_id") or ""),
            "draft": {
                "recipient": recipient,
                "subject": str(normalized.get("draft_subject") or ""),
                "body_text": str(normalized.get("draft_body") or ""),
                "thread_id": str(normalized.get("thread_id") or ""),
            },
            "detail": str(normalized.get("detail") or "").strip() or None,
            "artifacts": list(normalized.get("artifacts") or []),
        }
    if route_endpoint == "office.send_email":
        preview = dict(normalized.get("preview") or {})
        recipient = str(preview.get("to") or original_parameters.get("recipient") or original_parameters.get("to") or "").strip()
        subject = str(preview.get("subject") or original_parameters.get("subject") or "").strip()
        body_preview = str(preview.get("body") or original_parameters.get("body_text") or original_parameters.get("body") or "")
        return {
            "status": _canonicalize_external_office_status(normalized.get("status")),
            "recipient": recipient,
            "subject": subject,
            "body_preview": body_preview,
            "message_id": normalized.get("message_id"),
            "detail": str(normalized.get("detail") or "").strip() or None,
            "artifacts": list(normalized.get("artifacts") or []),
        }
    return normalized


def _normalize_external_office_payload(
    route_endpoint: str,
    payload: dict[str, Any],
    *,
    original_parameters: dict[str, Any],
) -> dict[str, Any]:
    if route_endpoint.startswith("office.email") or route_endpoint in {"office.draft_reply", "office.send_email"}:
        return _normalize_external_office_mail_payload(
            route_endpoint,
            payload,
            original_parameters=original_parameters,
        )
    return dict(payload or {})


def _execute_external_office_skill(
    *,
    route_endpoint: str,
    parameters: dict[str, Any],
    session_id: str | None,
) -> dict[str, Any] | None:
    capability = _external_office_capability(route_endpoint)
    if not capability:
        return None
    registry = SkillRepoRegistry()
    registered = registry.resolve_capability(capability)
    if registered is None or registered.status != "enabled" or registered.mode != "local_plugin":
        return None
    skill = load_local_plugin_skill(registered)
    translated_parameters = _translate_external_office_request(route_endpoint, parameters)
    request = TaskRequest(
        task_id=f"office-skill-{uuid4().hex}",
        task_type=capability,
        capability=capability,
        parameters=translated_parameters,
        risk_class=_EXTERNAL_OFFICE_RISK_CLASS.get(capability, "read_only"),
        session_id=session_id,
    )
    result = skill.execute(request)
    return _normalize_external_office_payload(
        route_endpoint,
        _payload_from_task_result(result),
        original_parameters=dict(parameters or {}),
    )


def _execute_external_office_mail_skill(
    *,
    route_endpoint: str,
    parameters: dict[str, Any],
    session_id: str | None,
) -> dict[str, Any] | None:
    if not _external_office_mail_capability(route_endpoint):
        return None
    return _execute_external_office_skill(
        route_endpoint=route_endpoint,
        parameters=parameters,
        session_id=session_id,
    )


def _execute_external_office_calendar_skill(
    *,
    route_endpoint: str,
    parameters: dict[str, Any],
    session_id: str | None,
) -> dict[str, Any] | None:
    if not _external_office_calendar_capability(route_endpoint):
        return None
    return _execute_external_office_skill(
        route_endpoint=route_endpoint,
        parameters=parameters,
        session_id=session_id,
    )


def _execute_external_office_reminder_skill(
    *,
    route_endpoint: str,
    parameters: dict[str, Any],
    session_id: str | None,
) -> dict[str, Any] | None:
    if not _external_office_reminder_capability(route_endpoint):
        return None
    return _execute_external_office_skill(
        route_endpoint=route_endpoint,
        parameters=parameters,
        session_id=session_id,
    )


def _execute_external_office_docs_skill(
    *,
    route_endpoint: str,
    parameters: dict[str, Any],
    session_id: str | None,
) -> dict[str, Any] | None:
    if not _external_office_docs_capability(route_endpoint):
        return None
    return _execute_external_office_skill(
        route_endpoint=route_endpoint,
        parameters=parameters,
        session_id=session_id,
    )


async def _invoke_office_skill_with_fallback(
    *,
    allow_external_skill_repo: bool,
    external_runner,
    route_endpoint: str,
    parameters: dict[str, Any],
    session_id: str | None,
    local_callable,
) -> dict[str, Any]:
    if allow_external_skill_repo:
        payload = await asyncio.to_thread(
            external_runner,
            route_endpoint=route_endpoint,
            parameters=parameters,
            session_id=session_id,
        )
        if payload is not None:
            return payload
    return await asyncio.to_thread(local_callable, **parameters)


def _looks_like_send_email_request(message: str) -> bool:
    normalized = _normalize(message)
    has_email = _EMAIL_PATTERN.search(str(message or "")) is not None
    has_verb = any(token in normalized for token in _SEND_INTENT_TOKENS)
    has_mail_noun = "mail" in normalized or "email" in normalized
    return has_email and has_verb and has_mail_noun


def _looks_like_explicit_send_email_payload(message: str) -> bool:
    raw = str(message or "").strip()
    subject_match = _SUBJECT_MARKER_PATTERN.search(raw)
    body_match = _BODY_MARKER_PATTERN.search(raw)
    if not subject_match or not body_match:
        return False
    if subject_match.start() > body_match.start():
        return False
    recipient_match = _EMAIL_PATTERN.search(raw[: subject_match.start()])
    return recipient_match is not None


def _looks_like_draft_reply_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _DRAFT_INTENT_PHRASES)


def _looks_like_daily_brief_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _DAILY_BRIEF_PHRASES)


def _looks_like_email_triage_request(message: str) -> bool:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in _EMAIL_TRIAGE_HINTS) or any(token in normalized for token in ("tom tat", "tóm tắt", "tong hop", "tổng hợp", "bao cao", "báo cáo")):
        return True
    if any(phrase in normalized for phrase in _EMAIL_OPEN_UI_HINTS):
        return False
    return ("email" in normalized or "mail" in normalized) and any(
        token in normalized for token in ("kiem tra", "xem", "inbox")
    )


def _looks_like_open_email_ui_request(message: str) -> bool:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in _EMAIL_TRIAGE_HINTS) or any(token in normalized for token in ("tom tat", "tóm tắt", "tong hop", "tổng hợp", "bao cao", "báo cáo")):
        return False
    return any(phrase in normalized for phrase in _EMAIL_OPEN_UI_HINTS)


def _looks_like_compose_email_ui_request(message: str) -> bool:
    normalized = _normalize(message)
    if _looks_like_draft_reply_request(message):
        return False
    if _looks_like_explicit_send_email_payload(message):
        return False
    if "tra loi" in normalized or "reply" in normalized:
        return False
    return any(phrase in normalized for phrase in _EMAIL_COMPOSE_UI_HINTS)

def _looks_like_email_stats_request(message: str) -> bool:
    normalized = _normalize(message)
    if any(token in normalized for token in ("phan loai", "triage", "classify", "category")):
        return False
    if any(phrase in normalized for phrase in _EMAIL_STATS_HINTS):
        return True
    tokens = set(normalized.split())
    has_mail = "email" in normalized or "mail" in normalized
    has_stats = (
        "thong ke" in normalized
        or "bao nhieu" in normalized
        or bool(tokens.intersection({"dem", "count", "stats"}))
    )
    has_today = any(token in normalized for token in ("hom nay", "trong ngay", "today"))
    return has_mail and (has_stats or has_today)


def _looks_like_calendar_agenda_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _CALENDAR_AGENDA_HINTS)


def _looks_like_create_calendar_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _CREATE_CALENDAR_HINTS)


def _looks_like_reminder_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _REMINDER_HINTS)


def _looks_like_meeting_prep_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _MEETING_PREP_HINTS)


def _looks_like_meeting_notes_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _MEETING_NOTES_HINTS)


def _looks_like_document_compose_request(message: str) -> bool:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in _DOCUMENT_COMPOSE_HINTS):
        return True
    compose_verbs = ("soan", "viet", "tao", "lap", "draft", "compose", "write", "create")
    document_targets = ("tai lieu", "van ban", "word", "google docs", "document", "doc")
    return any(verb in normalized for verb in compose_verbs) and any(
        target in normalized for target in document_targets
    )


def _looks_like_drive_summary_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _DRIVE_SUMMARY_HINTS)


def _extract_days_ahead(message: str, *, default: int) -> int:
    normalized = _normalize(message)
    if "tuan nay" in normalized:
        return 7
    if "ngay mai" in normalized:
        return 2
    if "hom nay" in normalized:
        return 1
    match = re.search(r"\b(?P<days>\d{1,2})\s+ngay\b", normalized)
    if match is None:
        return default
    try:
        return max(1, min(int(match.group("days")), 14))
    except ValueError:
        return default


def _extract_count(message: str, *, default: int, minimum: int = 1, maximum: int = 10) -> int:
    match = _COUNT_PATTERN.search(str(message or ""))
    if match is None:
        return default
    try:
        return max(minimum, min(int(match.group("count")), maximum))
    except ValueError:
        return default


def _extract_email_triage_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_email_triage_request(message):
        return None
    normalized = _normalize(message)
    query = "in:inbox -category:promotions newer_than:7d"
    address_match = _EMAIL_PATTERN.search(str(message or ""))
    if address_match is not None:
        query = f"from:{address_match.group('email')}"
    elif "hom nay" in normalized or "ngay nay" in normalized or "trong ngay" in normalized or "today" in normalized:
        query = "in:inbox newer_than:1d"
    elif "chua doc" in normalized or "unread" in normalized:
        query = "in:inbox is:unread"
    return {
        "query": query,
        "max_results": _extract_count(message, default=20, maximum=50),
    }


def _extract_open_email_ui_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_open_email_ui_request(message):
        return None
    return {
        "url": "https://mail.google.com/mail/u/0/#inbox",
        "label": "Gmail inbox",
    }


def _extract_compose_email_ui_request(message: str) -> dict[str, Any] | None:
    raw = str(message or "").strip()
    if not _looks_like_compose_email_ui_request(raw):
        return None

    recipient_match = _EMAIL_PATTERN.search(raw)
    recipient = str(recipient_match.group("email") if recipient_match else "").strip()
    subject_match = _SUBJECT_MARKER_PATTERN.search(raw)
    body_match = _BODY_MARKER_PATTERN.search(raw)

    subject = ""
    body_text = ""
    if subject_match and body_match and subject_match.start() < body_match.start():
        subject = _clean_value(raw[subject_match.end() : body_match.start()])
        body_text = _clean_value(raw[body_match.end() :])
    elif body_match:
        body_text = _clean_value(raw[body_match.end() :])

    query_payload = {"tf": "cm", "fs": "1"}
    if recipient:
        query_payload["to"] = recipient
    if subject:
        query_payload["su"] = subject
    if body_text:
        query_payload["body"] = body_text
    compose_url = f"https://mail.google.com/mail/u/0/?{urlencode(query_payload)}"
    return {
        "url": compose_url,
        "label": "Gmail compose",
        "recipient": recipient,
        "subject": subject,
        "body_text": body_text,
    }


def _extract_email_stats_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_email_stats_request(message):
        return None
    normalized = _normalize(message)
    query = "newer_than:1d"
    if "chua doc" in normalized or "unread" in normalized:
        query = "newer_than:1d is:unread"
    address_match = _EMAIL_PATTERN.search(str(message or ""))
    if address_match is not None:
        query = f"from:{address_match.group('email')} newer_than:1d"
    return {
        "query": query,
        "max_results": _extract_count(message, default=25, maximum=50),
    }


def _extract_calendar_agenda_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_calendar_agenda_request(message):
        return None
    return {
        "calendar_id": "primary",
        "days_ahead": _extract_days_ahead(message, default=1),
        "max_results": _extract_count(message, default=5, maximum=10),
    }


def _extract_between_markers(raw: str, start_pattern: re.Pattern, end_patterns: list[re.Pattern]) -> tuple[str, int] | None:
    start_match = start_pattern.search(raw)
    if start_match is None:
        return None
    end = len(raw)
    for pattern in end_patterns:
        match = pattern.search(raw, start_match.end())
        if match is not None:
            end = min(end, match.start())
    return _clean_value(raw[start_match.end() : end]), end


def _extract_create_calendar_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_create_calendar_request(message):
        return None
    raw = str(message or "").strip()
    title_pattern = re.compile(r"\b(?:tieu de|title|ten|summary)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    start_pattern = re.compile(r"\b(?:bat dau|start|luc|vao luc)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    end_pattern = re.compile(r"\b(?:ket thuc|end)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    location_pattern = re.compile(r"\b(?:dia diem|location|tai)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    body_pattern = re.compile(r"\b(?:noi dung|mo ta|description|agenda)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    title = ""
    title_value = _extract_between_markers(raw, title_pattern, [start_pattern, end_pattern, location_pattern, body_pattern])
    if title_value is not None:
        title = title_value[0]
    datetimes = [match.group(0) for match in _DATETIME_PATTERN.finditer(raw)]
    start = datetimes[0] if datetimes else ""
    end = datetimes[1] if len(datetimes) > 1 else ""
    start_value = _extract_between_markers(raw, start_pattern, [end_pattern, location_pattern, body_pattern])
    if start_value is not None:
        start_match = _DATETIME_PATTERN.search(start_value[0])
        if start_match is not None:
            start = start_match.group(0)
    end_value = _extract_between_markers(raw, end_pattern, [location_pattern, body_pattern])
    if end_value is not None:
        end_match = _DATETIME_PATTERN.search(end_value[0])
        if end_match is not None:
            end = end_match.group(0)
    location = ""
    location_value = _extract_between_markers(raw, location_pattern, [body_pattern])
    if location_value is not None:
        location = location_value[0]
    description = ""
    body_value = _extract_between_markers(raw, body_pattern, [])
    if body_value is not None:
        description = body_value[0]
    attendees = [match.group("email") for match in _EMAIL_PATTERN.finditer(raw)]
    if not title:
        normalized = _normalize(raw)
        for phrase in _CREATE_CALENDAR_HINTS:
            normalized = normalized.replace(phrase, " ")
        title = " ".join(part for part in normalized.split() if part not in {"giup", "toi", "cho", "voi"} and "2026" not in part)[:80]
    if not title or not start or not end:
        return None
    return {
        "summary": title,
        "start": start,
        "end": end,
        "description": description,
        "location": location,
        "attendees": attendees,
        "calendar_id": "primary",
    }


def _extract_reminder_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_reminder_request(message):
        return None
    raw = str(message or "").strip()
    due_match = _DATETIME_PATTERN.search(raw)
    if due_match is None:
        return None
    due_at = due_match.group(0)
    normalized = _normalize(raw)
    priority = "normal"
    if any(token in normalized for token in ("urgent", "gap", "khan", "high priority")):
        priority = "urgent"
    elif any(token in normalized for token in ("cao", "high")):
        priority = "high"
    elif any(token in normalized for token in ("thap", "low")):
        priority = "low"
    title = raw[: due_match.start()].strip(" :-,\n\t")
    for phrase in ("nhac toi", "nhac minh", "remind me", "reminder", "deadline", "han chot", "luc", "vao luc", "due"):
        title = re.sub(rf"\b{re.escape(phrase)}\b", " ", title, flags=re.IGNORECASE)
    title = _clean_value(" ".join(title.split()))
    if not title:
        tail = raw[due_match.end() :].strip(" :-,\n\t")
        title = _clean_value(tail) or "Office reminder"
    return {
        "title": title,
        "due_at": due_at,
        "priority": priority,
        "source": "chat",
    }


def _extract_meeting_prep_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_meeting_prep_request(message):
        return None
    raw = str(message or "")
    event_match = _EVENT_ID_PATTERN.search(raw)
    return {
        "event_id": str(event_match.group("event_id") if event_match is not None else "").strip(),
        "calendar_id": "primary",
        "days_ahead": _extract_days_ahead(message, default=7),
    }


def _extract_meeting_notes_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_meeting_notes_request(message):
        return None
    raw = str(message or "").strip()
    title_pattern = re.compile(r"\b(?:tieu de|title|ten)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    body_pattern = re.compile(r"\b(?:noi dung|transcript|notes|bien ban)\b(?:\s+(?:la|lÃ ))?\s*[:\-]?", re.IGNORECASE)
    body_match = body_pattern.search(raw)
    explicit_body_pattern = re.compile(r"\b(?:noi dung|transcript|notes)\b(?:\s+(?:la|lÃ))?\s*[:\-]?", re.IGNORECASE)
    body_match = explicit_body_pattern.search(raw) or body_match
    if body_match is None:
        return None
    title = "Meeting notes"
    title_match = title_pattern.search(raw)
    if title_match is not None and title_match.start() < body_match.start():
        title = _clean_value(raw[title_match.end() : body_match.start()]) or title
    transcript = _clean_value(raw[body_match.end() :])
    if len(transcript) < 20:
        return None
    return {
        "title": title,
        "transcript": transcript,
        "source": "chat",
    }


def _extract_document_compose_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_document_compose_request(message):
        return None
    raw = str(message or "").strip()
    title_pattern = re.compile(r"\b(?:tieu de|title|ten)\b(?:\s+(?:la|lÃƒÂ ))?\s*[:\-]?", re.IGNORECASE)
    body_pattern = re.compile(r"\b(?:noi dung|brief|yeu cau|chu de)\b(?:\s+(?:la|lÃƒÂ ))?\s*[:\-]?", re.IGNORECASE)
    title = "Office document draft"
    brief = ""
    body_match = body_pattern.search(raw)
    title_match = title_pattern.search(raw)
    if title_match is not None and body_match is not None and title_match.start() < body_match.start():
        title = _clean_value(raw[title_match.end() : body_match.start()]) or title
        brief = _clean_value(raw[body_match.end() :])
    elif body_match is not None:
        brief = _clean_value(raw[body_match.end() :])
    else:
        normalized = _normalize(raw)
        brief = raw
        for phrase in _DOCUMENT_COMPOSE_HINTS:
            if phrase in normalized:
                brief = _clean_value(raw[len(phrase) :])
                break
    if len(brief) < 12:
        return None
    document_type = "document"
    normalized = _normalize(raw)
    if "proposal" in normalized:
        document_type = "proposal"
    elif "thong bao" in normalized or "announcement" in normalized:
        document_type = "announcement"
    elif "memo" in normalized:
        document_type = "memo"
    elif "outline" in normalized or "dan y" in normalized:
        document_type = "outline"
    return {
        "title": title,
        "brief": brief,
        "document_type": document_type,
        "audience": "",
        "tone": "professional",
        "source": "chat",
    }


def _extract_drive_summary_request(message: str) -> dict[str, Any] | None:
    if not _looks_like_drive_summary_request(message):
        return None
    normalized = _normalize(message)
    topic = normalized
    for phrase in _DRIVE_SUMMARY_HINTS:
        topic = topic.replace(phrase, " ")
    for phrase in ("giup toi", "cho toi", "giup", "tom tat", "phan tich", "xem", "file", "tai lieu", "bao cao"):
        topic = topic.replace(phrase, " ")
    topic = " ".join(part for part in topic.split() if len(part) > 1)
    query = ""
    if topic:
        terms = [term for term in topic.split()[:3] if term]
        if terms:
            query = " and ".join(f"name contains '{term}'" for term in terms)
            query = f"({query}) and trashed=false"
    return {
        "query": query,
        "page_size": _extract_count(message, default=5, maximum=10),
        "modified_within_days": 14 if "bao cao" in normalized else 7,
    }


def _format_email_triage_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status != "completed":
        return str(payload.get("detail") or "Khong the tom tat hop thu luc nay.").strip()
    items = list(payload.get("items") or [])
    category_counts: dict[str, int] = {}
    for item in items:
        category = str(dict(item).get("category") or "unknown").strip().lower() or "unknown"
        category_counts[category] = int(category_counts.get(category) or 0) + 1
    lines = [
        f"Da thong ke {int(payload.get('message_count') or 0)} email, can chu y {int(payload.get('attention_count') or 0)}.",
    ]
    if category_counts:
        lines.append("Phan loai:")
        for category, count in sorted(category_counts.items(), key=lambda pair: (-pair[1], pair[0])):
            lines.append(f"- {category}: {count}")
    _append_context_evidence(lines, payload)
    return "\n".join(lines)


def _format_email_stats_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status != "completed":
        return str(payload.get("detail") or "Khong the thong ke email luc nay.").strip()
    stats = dict(payload.get("stats") or {})
    lines = [
        f"Thong ke email hom nay: {int(payload.get('message_count') or 0)} email.",
        f"- Chua doc: {int(stats.get('unread_count') or 0)}",
        f"- Quan trong: {int(stats.get('important_count') or 0)}",
        f"- Can chu y: {int(stats.get('attention_count') or 0)}",
        f"- Co dinh kem: {int(stats.get('attachment_count') or 0)}",
    ]
    top_senders = list(payload.get("top_senders") or [])
    if top_senders:
        lines.append("Nguoi gui noi bat:")
        for item in top_senders[:3]:
            lines.append(f"- {str(dict(item).get('sender') or 'unknown').strip()}: {int(dict(item).get('count') or 0)}")
    _append_context_evidence(lines, payload)
    return "\n".join(lines)


def _format_calendar_agenda_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status != "completed":
        return str(payload.get("detail") or "Khong the doc lich luc nay.").strip()
    count = int(payload.get("event_count") or 0)
    lines = [f"Da tong hop {count} su kien lich."]
    items = list(payload.get("items") or [])
    if items:
        lines.append("Su kien sap toi:")
        for item in items[:3]:
            lines.append(
                f"- {str(item.get('summary') or '(Untitled event)').strip()} | {str(item.get('start') or 'unscheduled').strip()}"
            )
    _append_context_evidence(lines, payload)
    return "\n".join(lines)


def _format_meeting_prep_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status not in {"completed", "partial"}:
        return str(payload.get("detail") or "Khong the chuan bi hop luc nay.").strip()
    if not bool(payload.get("meeting_found")):
        return str(payload.get("detail") or "Khong tim thay cuoc hop phu hop.").strip()
    event = dict(payload.get("meeting_event") or {})
    checklist = list(payload.get("checklist") or [])
    lines = [
        f"Meeting prep san sang cho: {str(event.get('summary') or '(Untitled event)').strip()}",
        f"Thoi gian: {str(event.get('start') or 'unknown').strip()}",
    ]
    if checklist:
        lines.append("Checklist:")
        for item in checklist[:4]:
            lines.append(f"- {str(item).strip()}")
    _append_context_evidence(lines, payload)
    return "\n".join(lines)


def _format_meeting_notes_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status != "completed":
        return str(payload.get("detail") or "Khong the tom tat bien ban hop luc nay.").strip()
    lines = [
        f"Meeting notes summary: {str(payload.get('title') or 'Meeting notes').strip()}",
        f"Tom tat: {str(payload.get('summary') or '').strip()}",
    ]
    decisions = list(payload.get("decisions") or [])
    if decisions:
        lines.append("Quyet dinh:")
        for item in decisions[:4]:
            lines.append(f"- {str(item).strip()}")
    action_items = list(payload.get("action_items") or [])
    if action_items:
        lines.append("Action items:")
        for item in action_items[:5]:
            lines.append(f"- {str(item).strip()}")
    risks = list(payload.get("risks") or [])
    if risks:
        lines.append("Rui ro/blockers:")
        for item in risks[:4]:
            lines.append(f"- {str(item).strip()}")
    _append_context_evidence(lines, payload, limit=1)
    return "\n".join(lines)


def _format_document_compose_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status != "completed":
        return str(payload.get("detail") or "Khong the soan van ban luc nay.").strip()
    lines = [
        f"Da soan ban nhap: {str(payload.get('title') or 'Office document draft').strip()}",
        f"Loai: {str(payload.get('document_type') or 'document').strip()} | Tone: {str(payload.get('tone') or 'professional').strip()}",
        "",
        str(payload.get("body_text") or "").strip(),
    ]
    _append_context_evidence(lines, payload, limit=1)
    return "\n".join(line for line in lines if line is not None)


def _format_drive_summary_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status != "completed":
        return str(payload.get("detail") or "Khong the tom tat tai lieu luc nay.").strip()
    lines = [f"Da tong hop {int(payload.get('file_count') or 0)} file/tai lieu lien quan."]
    categories = dict(payload.get("categories") or {})
    if categories:
        lines.append("Loai file:")
        for category, count in sorted(categories.items(), key=lambda pair: (-int(pair[1] or 0), pair[0])):
            lines.append(f"- {category}: {int(count or 0)}")
    highlights = list(payload.get("highlights") or [])
    if highlights:
        lines.append("Tai lieu noi bat:")
        for item in highlights[:3]:
            lines.append(
                f"- {str(item.get('name') or '(Unnamed file)').strip()} | {str(item.get('category') or 'other').strip()}"
            )
    _append_context_evidence(lines, payload)
    return "\n".join(lines)


def _format_composite_office_content(payload: dict[str, Any]) -> str:
    sections: list[str] = []
    if isinstance(payload.get("email_triage"), dict):
        sections.append(_format_email_triage_content(dict(payload.get("email_triage") or {})))
    if isinstance(payload.get("draft_reply"), dict):
        sections.append(_office_result_content(dict(payload.get("draft_reply") or {}), mode="draft_reply"))
    if isinstance(payload.get("drive_summary"), dict):
        sections.append(_format_drive_summary_content(dict(payload.get("drive_summary") or {})))
    if isinstance(payload.get("calendar_agenda"), dict):
        sections.append(_format_calendar_agenda_content(dict(payload.get("calendar_agenda") or {})))
    if isinstance(payload.get("meeting_prep"), dict):
        sections.append(_format_meeting_prep_content(dict(payload.get("meeting_prep") or {})))
    recommendations = [str(item).strip() for item in list(payload.get("recommendations") or []) if str(item).strip()]
    if recommendations:
        sections.append("Goi y tiep theo:\n" + "\n".join(f"- {item}" for item in recommendations[:4]))
    return "\n\n".join(section for section in sections if section.strip())


def _format_daily_brief_content(payload: dict[str, Any]) -> str:
    status = str(payload.get("status") or "").strip()
    if status not in {"completed", "partial"}:
        return str(payload.get("detail") or "Khong the tao daily brief luc nay.").strip()
    focus = dict(payload.get("focus_items") or {})
    lines = [
        "Day la office brief hien tai:",
        f"- Email can chu y: {len(list(focus.get('emails') or []))}",
        f"- File can xem: {len(list(focus.get('drive_files') or []))}",
        f"- Su kien sap toi: {len(list(focus.get('calendar_events') or []))}",
        f"- Reminder dang mo: {len(list(focus.get('reminders') or []))}",
    ]
    recommendations = list(payload.get("recommendations") or [])
    if recommendations:
        lines.append("Goi y:")
        for item in recommendations[:3]:
            lines.append(f"- {str(item).strip()}")
    _append_context_evidence(lines, payload)
    return "\n".join(lines)


def _append_context_evidence(lines: list[str], payload: dict[str, Any], *, limit: int = 2) -> None:
    context_pack = dict(payload.get("context_pack") or {})
    citations = [dict(item) for item in list(context_pack.get("citations") or []) if isinstance(item, dict)]
    if not citations:
        return
    lines.append("Bang chung:")
    for item in citations[:limit]:
        label = str(item.get("label") or item.get("artifact_id") or "unknown").strip()
        url = str(item.get("url") or "").strip()
        if url:
            lines.append(f"- {label} | {url}")
        else:
            lines.append(f"- {label}")


def _latest_office_action(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(turns, list):
        return None
    for item in reversed(turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict):
            continue
        office_action = meta.get("office_action")
        if isinstance(office_action, dict):
            payload = dict(office_action)
            payload.setdefault("action", str(meta.get("action") or "").strip())
            return payload
    return None


def _looks_like_followup_detail(message: str) -> bool:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in _FOLLOWUP_DETAIL_HINTS):
        return True
    return any(
        phrase in normalized
        for phrase in (
            "cai dau tien",
            "muc dau tien",
            "email dau tien",
            "mail dau tien",
            "file dau tien",
            "su kien dau tien",
            "item dau tien",
        )
    )


def _looks_like_followup_draft_reply(message: str) -> bool:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in _FOLLOWUP_DRAFT_REPLY_HINTS):
        return True
    has_reply = "tra loi" in normalized or "reply" in normalized
    has_context_ref = any(phrase in normalized for phrase in ("nguoi do", "email do", "mail do", "cai dau tien", "muc dau tien"))
    return has_reply and has_context_ref


def _extract_followup_index(message: str) -> int:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in ("dau tien", "first")):
        return 0
    if any(phrase in normalized for phrase in ("thu hai", "cai hai", "second")):
        return 1
    if any(phrase in normalized for phrase in ("thu ba", "cai ba", "third")):
        return 2
    match = _ORDINAL_PATTERN.search(normalized)
    if match is None:
        return 0
    try:
        return max(0, int(match.group("index")) - 1)
    except ValueError:
        return 0


def _office_item_kind(action: dict[str, Any], source: str) -> str:
    workflow = str(action.get("workflow") or action.get("action") or action.get("source_action") or "").strip()
    if "email" in workflow or source in {"items", "emails", "email_triage"}:
        return "email"
    if "drive" in workflow or source in {"drive_files", "drive_summary"}:
        return "drive"
    if "calendar" in workflow or source in {"calendar_events", "calendar_agenda", "meeting_event"}:
        return "calendar"
    return "item"


def _collect_office_items(action: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def add_many(values, *, source: str, kind: str | None = None) -> None:
        for raw in list(values or []):
            if not isinstance(raw, dict):
                continue
            item = dict(raw)
            item.setdefault("_office_source", source)
            item.setdefault("_office_kind", kind or _office_item_kind(action, source))
            items.append(item)

    selected = action.get("selected_item")
    if isinstance(selected, dict):
        add_many([selected], source=str(action.get("source_action") or "selected_item"), kind=selected.get("_office_kind"))
    add_many(action.get("items"), source="items")
    if isinstance(action.get("meeting_event"), dict) and action.get("meeting_event"):
        add_many([action.get("meeting_event")], source="meeting_event", kind="calendar")
    focus = action.get("focus_items")
    if isinstance(focus, dict):
        add_many(focus.get("emails"), source="emails", kind="email")
        add_many(focus.get("drive_files"), source="drive_files", kind="drive")
        add_many(focus.get("calendar_events"), source="calendar_events", kind="calendar")
    nested_sources = (
        ("email_triage", "email"),
        ("email_stats_today", "email"),
        ("drive_summary", "drive"),
        ("calendar_agenda", "calendar"),
    )
    for key, kind in nested_sources:
        nested = action.get(key)
        if isinstance(nested, dict):
            add_many(nested.get("items") or nested.get("highlights"), source=key, kind=kind)
    return items


def _select_office_item(action: dict[str, Any], message: str, *, kind: str | None = None) -> tuple[int, dict[str, Any]] | None:
    candidates = _collect_office_items(action)
    if kind:
        candidates = [item for item in candidates if str(item.get("_office_kind") or "") == kind]
    if not candidates:
        return None
    index = _extract_followup_index(message)
    if index >= len(candidates):
        index = 0
    return index, dict(candidates[index])


def _format_office_item_detail(item: dict[str, Any], *, index: int, source_action: str) -> str:
    kind = str(item.get("_office_kind") or "item").strip()
    lines = [f"Chi tiet muc #{index + 1} tu {source_action or 'office context'}:"]
    if kind == "email":
        lines.extend(
            [
                f"- Tieu de: {str(item.get('subject') or '(No subject)').strip()}",
                f"- Nguoi gui: {str(item.get('from') or 'unknown').strip()}",
            ]
        )
        if str(item.get("date") or "").strip():
            lines.append(f"- Thoi gian: {str(item.get('date')).strip()}")
        if str(item.get("category") or "").strip():
            lines.append(f"- Phan loai: {str(item.get('category')).strip()}")
        if str(item.get("snippet") or "").strip():
            lines.append(f"- Tom tat: {str(item.get('snippet')).strip()}")
        if str(item.get("web_url") or "").strip():
            lines.append(f"- Link: {str(item.get('web_url')).strip()}")
        return "\n".join(lines)
    if kind == "drive":
        lines.extend(
            [
                f"- Ten file: {str(item.get('name') or '(Unnamed file)').strip()}",
                f"- Loai: {str(item.get('category') or 'other').strip()}",
            ]
        )
        if str(item.get("modified_time") or "").strip():
            lines.append(f"- Cap nhat: {str(item.get('modified_time')).strip()}")
        if str(item.get("web_view_link") or "").strip():
            lines.append(f"- Link: {str(item.get('web_view_link')).strip()}")
        return "\n".join(lines)
    if kind == "calendar":
        lines.extend(
            [
                f"- Su kien: {str(item.get('summary') or '(Untitled event)').strip()}",
                f"- Bat dau: {str(item.get('start') or 'unknown').strip()}",
            ]
        )
        if str(item.get("location") or "").strip():
            lines.append(f"- Dia diem: {str(item.get('location')).strip()}")
        link = str(item.get("meeting_link") or item.get("html_link") or "").strip()
        if link:
            lines.append(f"- Link: {link}")
        return "\n".join(lines)
    for key in ("name", "summary", "subject", "id", "detail"):
        value = str(item.get(key) or "").strip()
        if value:
            lines.append(f"- {key}: {value}")
    return "\n".join(lines)


def _latest_office_pending_send(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(turns, list):
        return None
    for item in reversed(turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict) or "pending_action" not in meta:
            continue
        pending = meta.get("pending_action")
        if not isinstance(pending, dict):
            continue
        if str(pending.get("control_mode") or "").strip() != "office":
            continue
        if str(pending.get("status") or "pending").strip() != "pending":
            return None
        if str(pending.get("action") or "").strip() != "send_email_confirmation":
            return None
        return dict(pending)
    return None


def _latest_office_pending_calendar_event(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(turns, list):
        return None
    for item in reversed(turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict) or "pending_action" not in meta:
            continue
        pending = meta.get("pending_action")
        if not isinstance(pending, dict):
            continue
        if str(pending.get("control_mode") or "").strip() != "office":
            continue
        if str(pending.get("status") or "pending").strip() != "pending":
            return None
        if str(pending.get("action") or "").strip() != "create_calendar_event_confirmation":
            return None
        return dict(pending)
    return None


def _latest_office_pending_reminder(turns: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not isinstance(turns, list):
        return None
    for item in reversed(turns):
        if item.get("role") != "assistant":
            continue
        meta = item.get("meta")
        if not isinstance(meta, dict) or "pending_action" not in meta:
            continue
        pending = meta.get("pending_action")
        if not isinstance(pending, dict):
            continue
        if str(pending.get("control_mode") or "").strip() != "office":
            continue
        if str(pending.get("status") or "pending").strip() != "pending":
            return None
        if str(pending.get("action") or "").strip() != "create_reminder_confirmation":
            return None
        return dict(pending)
    return None


def _extract_send_email_request(message: str) -> dict[str, Any] | None:
    raw = str(message or "").strip()
    normalized = _normalize(raw)
    prefix = next((item for item in _SEND_PREFIX_PATTERNS if normalized.startswith(item)), "")
    if not prefix and not _looks_like_send_email_request(raw):
        return None

    subject_match = _SUBJECT_MARKER_PATTERN.search(raw)
    body_match = _BODY_MARKER_PATTERN.search(raw)
    if not subject_match or not body_match:
        return None
    if subject_match.start() > body_match.start():
        return None

    recipient_match = _EMAIL_PATTERN.search(raw[: subject_match.start()])
    recipient = str(recipient_match.group("email") if recipient_match else "").strip()
    subject = _clean_value(raw[subject_match.end() : body_match.start()])
    body_text = _clean_value(raw[body_match.end() :])
    if not recipient or not subject or not body_text:
        return None
    return {
        "recipient": recipient,
        "subject": subject,
        "body_text": body_text,
    }


def _extract_draft_reply_request(message: str) -> dict[str, Any] | None:
    raw = str(message or "").strip()
    normalized = _normalize(raw)
    prefix = next((item for item in _DRAFT_PREFIX_PATTERNS if normalized.startswith(item)), "")
    if not prefix and not _looks_like_draft_reply_request(raw):
        return None
    instruction_match = _BODY_MARKER_PATTERN.search(raw)
    tone_match = _TONE_MARKER_PATTERN.search(raw)
    boundary_starts = [
        match.start()
        for match in (instruction_match, tone_match)
        if match is not None
    ]
    main_part = raw[: min(boundary_starts)].strip() if boundary_starts else raw
    message_id_match = _DRAFT_MESSAGE_ID_PATTERN.search(main_part)
    message_id = (
        str(message_id_match.group("message_id") or "").strip()
        if message_id_match is not None
        else (main_part.split()[-1].strip() if main_part.split() else "")
    )
    if not message_id:
        return None
    instruction = ""
    if instruction_match:
        instruction_end = tone_match.start() if tone_match and tone_match.start() > instruction_match.start() else len(raw)
        instruction = _clean_value(raw[instruction_match.end() : instruction_end])
    elif message_id_match is not None:
        tail = raw[message_id_match.end() :].strip()
        if tail.startswith(":") or tail.startswith("-"):
            instruction = _clean_value(tail[1:])
    tone = "professional"
    if tone_match:
        tone_end = instruction_match.start() if instruction_match and instruction_match.start() > tone_match.start() else len(raw)
        tone = _clean_value(raw[tone_match.end() : tone_end]) or "professional"
    return {
        "message_id": message_id,
        "instruction": instruction,
        "tone": tone,
    }


def _looks_like_confirm_send(message: str, is_confirmation_only) -> bool:
    normalized = _normalize(message)
    return bool(is_confirmation_only(message) or any(item in normalized for item in _CONFIRM_SEND_PATTERNS))


def _looks_like_cancel_send(message: str) -> bool:
    normalized = _normalize(message)
    return any(normalized.startswith(item) for item in _CANCEL_SEND_PATTERNS)


def _looks_like_confirm_calendar_event(message: str, is_confirmation_only) -> bool:
    normalized = _normalize(message)
    return bool(is_confirmation_only(message) or any(normalized.startswith(item) for item in _CONFIRM_CALENDAR_PATTERNS))


def _looks_like_cancel_calendar_event(message: str) -> bool:
    normalized = _normalize(message)
    return any(normalized.startswith(item) for item in _CANCEL_CALENDAR_PATTERNS)


def _looks_like_confirm_reminder(message: str, is_confirmation_only) -> bool:
    normalized = _normalize(message)
    return bool(is_confirmation_only(message) or any(normalized.startswith(item) for item in _CONFIRM_REMINDER_PATTERNS))


def _looks_like_cancel_reminder(message: str) -> bool:
    normalized = _normalize(message)
    return any(normalized.startswith(item) for item in _CANCEL_REMINDER_PATTERNS)


def _office_result_content(payload: dict[str, Any], *, mode: str) -> str:
    status = str(payload.get("status") or "").strip()
    if mode == "draft_reply" and status == "completed":
        draft = dict(payload.get("draft") or {})
        lines = [
            "Da soan nhap tra loi mail.",
            f"Nguoi nhan: {draft.get('recipient') or 'unknown'}",
            f"Tieu de: {draft.get('subject') or '(No subject)'}",
            "Noi dung du kien:",
            f"{draft.get('body_text') or ''}",
        ]
        _append_context_evidence(lines, payload, limit=1)
        lines.append("Neu dong y, hay nhan `xac nhan gui mail`.")
        return "\n".join(lines)
    if mode == "send_preview" and status == "needs_confirmation":
        lines = [
            "Email da san sang de gui nhung chua duoc xac nhan.",
            f"Nguoi nhan: {payload.get('recipient') or 'unknown'}",
            f"Tieu de: {payload.get('subject') or '(No subject)'}",
            "Noi dung du kien:",
            f"{payload.get('body_preview') or ''}",
        ]
        _append_context_evidence(lines, payload)
        lines.append("Neu dong y, hay nhan `xac nhan gui mail`.")
        return "\n".join(lines)
    if mode == "send_confirmed" and status == "completed":
        lines = [
            f"Da gui email den {payload.get('recipient') or 'unknown'}.",
            f"Tieu de: {payload.get('subject') or '(No subject)'}",
            f"Message ID: {payload.get('message_id') or 'unknown'}",
        ]
        _append_context_evidence(lines, payload, limit=1)
        return "\n".join(lines)
    if mode == "send_cancelled":
        return "Da huy yeu cau gui email dang cho xac nhan."
    if mode == "calendar_event_preview" and status == "needs_confirmation":
        lines = [
            "Su kien lich da san sang nhung chua duoc xac nhan.",
            f"Tieu de: {payload.get('summary') or '(Untitled event)'}",
            f"Bat dau: {payload.get('start') or 'unknown'}",
            f"Ket thuc: {payload.get('end') or 'unknown'}",
        ]
        if str(payload.get("location") or "").strip():
            lines.append(f"Dia diem: {payload.get('location')}")
        attendees = list(payload.get("attendees") or [])
        if attendees:
            lines.append(f"Khach moi: {', '.join(str(item) for item in attendees)}")
        if str(payload.get("description") or "").strip():
            lines.append(f"Noi dung: {payload.get('description')}")
        _append_context_evidence(lines, payload, limit=1)
        lines.append("Neu dong y, hay nhan `xac nhan tao lich`.")
        return "\n".join(lines)
    if mode == "calendar_event_confirmed" and status == "completed":
        lines = [
            f"Da tao su kien lich: {payload.get('summary') or '(Untitled event)'}.",
            f"Bat dau: {payload.get('start') or 'unknown'}",
            f"Ket thuc: {payload.get('end') or 'unknown'}",
        ]
        if str(payload.get("html_link") or "").strip():
            lines.append(f"Link: {payload.get('html_link')}")
        _append_context_evidence(lines, payload, limit=1)
        return "\n".join(lines)
    if mode == "calendar_event_cancelled":
        return "Da huy yeu cau tao su kien lich dang cho xac nhan."
    if mode == "reminder_preview" and status == "needs_confirmation":
        lines = [
            "Reminder da san sang nhung chua duoc xac nhan.",
            f"Viec: {payload.get('title') or '(Untitled reminder)'}",
            f"Han/nhac luc: {payload.get('due_at') or 'unknown'}",
            f"Uu tien: {payload.get('priority') or 'normal'}",
        ]
        _append_context_evidence(lines, payload, limit=1)
        lines.append("Neu dong y, hay nhan `xac nhan nhac`.")
        return "\n".join(lines)
    if mode == "reminder_confirmed" and status == "completed":
        return "\n".join(
            [
                f"Da luu reminder: {payload.get('title') or '(Untitled reminder)'}.",
                f"Han/nhac luc: {payload.get('due_at') or 'unknown'}",
                f"Uu tien: {payload.get('priority') or 'normal'}",
            ]
        )
    if mode == "reminder_cancelled":
        return "Da huy yeu cau tao reminder dang cho xac nhan."
    if mode == "followup_detail":
        return str(payload.get("detail") or "Khong tim thay muc office phu hop.").strip()
    if mode == "open_email_ui" and str(payload.get("status") or "") == "completed":
        label = str(payload.get("label") or "Gmail").strip()
        return f"Da mo truc tiep {label}."
    if mode == "compose_email_ui" and str(payload.get("status") or "") == "completed":
        recipient = str(payload.get("recipient") or "").strip()
        if recipient:
            return f"Da mo khung soan email cho {recipient}."
        return "Da mo khung soan email trong Gmail."
    if mode == "email_triage":
        return _format_email_triage_content(payload)
    if mode == "email_stats_today":
        return _format_email_stats_content(payload)
    if mode == "calendar_agenda":
        return _format_calendar_agenda_content(payload)
    if mode == "meeting_prep":
        return _format_meeting_prep_content(payload)
    if mode == "meeting_notes_summary":
        return _format_meeting_notes_content(payload)
    if mode == "compose_document":
        return _format_document_compose_content(payload)
    if mode == "drive_summary":
        return _format_drive_summary_content(payload)
    if mode == "daily_brief":
        return _format_daily_brief_content(payload)
    if mode == "composite_office":
        return _format_composite_office_content(payload)
    return str(payload.get("detail") or "Office action completed.").strip()


def _finalize_office_turn(
    *,
    history,
    kb,
    memory_module,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    content: str,
    action: str,
    office_detail: dict[str, Any],
    pending_action: dict[str, Any] | None,
    event_emitter=emit_event,
) -> dict[str, Any]:
    emit_event = event_emitter
    surface_payload = {
        "turn_kind": "action",
        "action_surface": "office",
        "domain_bucket": "work",
        "handler_family": "office_assistant",
        "routing_source": "office_router",
        "entry_module": "office",
    }
    intent = IntentDecision(
        intent=action,
        mode="chat",
        complexity="low",
        needs_knowledge=False,
        needs_execution=action in {"office_send_email", "office_send_email_confirmed"},
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    grounding_contract = memory_module.assess_grounding(kb, [], primary_lane="office")
    control_mode = "critical" if pending_action is not None else "chat"
    belief_summary = build_belief_summary(
        message=message,
        intent=intent,
        control={"control_mode": control_mode},
        surface_decision=SimpleNamespace(action_surface="office"),
        reasoning_advisory={
            "used": False,
            "latency_ms": 0,
            "error": None,
            "advisory": None,
            "model": None,
        },
        self_query=SimpleNamespace(activated=False, query_type=""),
        extra_observations=_office_extra_observations(office_detail=office_detail, pending_action=pending_action),
    )
    belief_summary = extend_belief_summary(
        belief_summary,
        extra_observations=_office_grounding_observations(grounding_contract),
    )
    runtime_control_mode = _office_runtime_control_mode(
        pending_action=pending_action,
        belief_summary=belief_summary,
    )
    assistant_meta = {
        "mode": intent.mode,
        "intent": intent.intent,
        "control_mode": runtime_control_mode,
        "action": action,
        "reasoning_would_escalate": False,
        "reasoning_escalation_reason": "not_needed",
        "reasoning_target_role": "planner_reasoner",
        "reasoning_advisory_used": False,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "belief_summary": belief_summary,
        "office_action": office_detail,
        "pending_action": pending_action,
        **surface_payload,
    }
    belief_policy_summary = evaluate_belief_policy(
        belief_summary=belief_summary,
        control_mode=runtime_control_mode,
        pending_action=pending_action,
        action=action,
        action_surface="office",
    )
    belief_policy_analytics = summarize_belief_policy_analytics(belief_policy_summary)
    assistant_meta["belief_policy_summary"] = belief_policy_summary
    assistant_meta["belief_policy_analytics"] = belief_policy_analytics
    memory_module.save_history_message(history, "assistant", content, meta=assistant_meta)
    record_belief_calibration_event(
        belief_summary=belief_summary,
        belief_policy_summary=belief_policy_summary,
        belief_policy_analytics=belief_policy_analytics,
        session_id=session_id,
        action=action,
        control_mode=runtime_control_mode,
    )
    emit_event(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "control_mode": runtime_control_mode,
            "action": action,
            "intent": intent.intent,
            "model": "office_assistant",
            "session_id": session_id or "default",
            "turn_note_last_mode": turn_note.get("last_mode"),
            "turn_note_open_loop": turn_note.get("open_loop"),
            "knowledge_hits": 0,
            "self_query_type": None,
            "reasoning_would_escalate": False,
            "reasoning_escalation_reason": "not_needed",
            "reasoning_target_role": "planner_reasoner",
            "reasoning_latency_ms": 0,
            "reasoning_advisory_used": False,
            "reasoning_model": None,
            "reasoning_error": None,
            "belief_summary": belief_summary,
            "belief_policy_summary": belief_policy_summary,
            "belief_policy_analytics": belief_policy_analytics,
            "intent_confidence_score": 1.0,
            "knowledge_conflict_score": memory_module.knowledge_conflict_score(kb),
            "answer_confidence_mode": grounding_contract.get("mode"),
            "answer_confidence_score": grounding_contract.get("confidence"),
            **surface_payload,
        },
    )
    emit_event(
        "belief_policy_evaluated",
        {
            "message": message,
            "session_id": session_id or "default",
            "intent": intent.intent,
            "control_mode": runtime_control_mode,
            "action": action,
            "belief_policy_summary": belief_policy_summary,
            "belief_policy_analytics": belief_policy_analytics,
            **surface_payload,
        },
    )
    record_routing_outcome(
        message=message,
        entry_module=surface_payload.get("entry_module"),
        action_surface=surface_payload.get("action_surface"),
        session_id=session_id,
    )
    return {
        "content": content,
        "model": "office_assistant",
        "mode": intent.mode,
        "control_mode": runtime_control_mode,
        "action": action,
        "intent": intent.intent,
        "complexity": intent.complexity,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "pending_action": pending_action,
        "desktop_action": None,
        "self_query_type": None,
        "reasoning_escalation": {
            "should_escalate": False,
            "reason": "not_needed",
            "priority": "low",
            "target_role": "planner_reasoner",
            "advisory_only": True,
        },
        "reasoning_advisory": {
            "used": False,
            "latency_ms": 0,
            "error": None,
            "advisory": None,
            "model": None,
        },
        "belief_summary": belief_summary,
        "belief_policy_summary": belief_policy_summary,
        "belief_policy_analytics": belief_policy_analytics,
        "grounding": grounding_contract,
        "knowledge_hits": [],
        "office_action": office_detail,
        **surface_payload,
    }


def _office_runtime_control_mode(*, pending_action: dict[str, Any] | None, belief_summary: dict[str, Any] | None) -> str:
    if pending_action is not None:
        return "critical"
    recommended_action = str(dict((belief_summary or {}).get("decision") or {}).get("recommended_action") or "").strip()
    if recommended_action == "ask_confirm":
        return "critical"
    return "chat"


def _office_grounding_observations(grounding_contract: dict[str, Any] | None) -> list[dict[str, Any]]:
    payload = dict(grounding_contract or {})
    if not payload:
        return []
    confidence = float(payload.get("confidence") or 0.0)
    confidence_bucket = "high" if confidence >= 0.85 else "medium" if confidence >= 0.6 else "low"
    return [
        {
            "source": "grounding_contract",
            "kind": "answer_grounding",
            "reliability": belief_reliability("grounding_contract"),
            "summary": (
                f"mode={str(payload.get('mode') or 'unknown').strip()} "
                f"confidence={round(confidence, 2)} "
                f"confidence_bucket={confidence_bucket} "
                f"primary_lane={str(payload.get('primary_lane') or 'office').strip() or 'office'}"
            ).strip(),
        }
    ]


def _office_extra_observations(*, office_detail: dict[str, Any], pending_action: dict[str, Any] | None) -> list[dict[str, Any]]:
    detail = dict(office_detail or {})
    if not detail and pending_action is None:
        return []
    payload_ready = any(
        str(detail.get(key) or "").strip()
        for key in ("recipient", "subject", "summary", "title", "start", "due_at")
    )
    attendee_count = len(list(detail.get("attendees") or [])) if isinstance(detail.get("attendees"), list) else 0
    return [
        {
            "source": "office_action",
            "kind": "action_status",
            "reliability": belief_reliability("office_action"),
            "summary": (
                f"status={str(detail.get('status') or 'unknown').strip()} "
                f"mode={str(detail.get('mode') or 'unknown').strip()} "
                f"payload_ready={str(payload_ready).lower()} "
                f"pending={str(pending_action is not None).lower()} "
                f"recipient={str(detail.get('recipient') or '').strip() or 'unknown'} "
                f"subject={str(detail.get('subject') or '').strip() or 'unknown'} "
                f"summary={str(detail.get('summary') or detail.get('title') or '').strip() or 'unknown'} "
                f"attendee_count={attendee_count}"
            ).strip(),
        }
    ]


def _office_route_from_envelope(route_envelope: dict[str, Any] | None) -> OfficeRouteEnvelope | None:
    envelope = dict(route_envelope or {})
    if str(envelope.get("action_surface") or "").strip().lower() != "office":
        return None
    endpoint = str(envelope.get("endpoint") or "").strip()
    if not endpoint.startswith("office."):
        return None
    return OfficeRouteEnvelope(
        endpoint=endpoint,
        arguments=dict(envelope.get("arguments") or {}),
        confidence=float(envelope.get("confidence") or 0.0),
        routing_source="route_envelope",
    )


async def try_handle_office_turn(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    settings,
    prior_turns: list[dict[str, Any]],
    office_module: OfficeAssistantModule | None = None,
    is_confirmation_only,
    route_envelope: dict[str, Any] | None = None,
    allow_route_replanning: bool = True,
    event_emitter=emit_event,
) -> dict[str, Any] | None:
    emit_event = event_emitter
    if _looks_like_benchmark_message(message):
        return None
    allow_external_skill_repo = office_module is None
    office_module = office_module or OfficeAssistantModule(
        state_dir=settings.state_dir,
        outputs_dir=settings.outputs_dir,
    )
    context_scope = _office_context_scope(session_id)
    pending_send = _latest_office_pending_send(prior_turns)
    pending_calendar_event = _latest_office_pending_calendar_event(prior_turns)
    pending_reminder = _latest_office_pending_reminder(prior_turns)
    pending_result = await maybe_handle_pending_office_turn(
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        office_module=office_module,
        context_scope=context_scope,
        pending_send=pending_send,
        pending_calendar_event=pending_calendar_event,
        pending_reminder=pending_reminder,
        is_confirmation_only=is_confirmation_only,
        event_emitter=event_emitter,
        looks_like_cancel_send=_looks_like_cancel_send,
        looks_like_confirm_send=_looks_like_confirm_send,
        looks_like_cancel_calendar_event=_looks_like_cancel_calendar_event,
        looks_like_confirm_calendar_event=_looks_like_confirm_calendar_event,
        looks_like_cancel_reminder=_looks_like_cancel_reminder,
        looks_like_confirm_reminder=_looks_like_confirm_reminder,
        office_result_content=_office_result_content,
        finalize_office_turn=_finalize_office_turn,
        invoke_office_skill_with_fallback=_invoke_office_skill_with_fallback,
        execute_external_office_calendar_skill=_execute_external_office_calendar_skill,
        execute_external_office_reminder_skill=_execute_external_office_reminder_skill,
        allow_external_skill_repo=allow_external_skill_repo,
    )
    if pending_result is not None:
        return pending_result

    latest_office_action = _latest_office_action(prior_turns)
    route = resolve_office_route(
        route_envelope=route_envelope,
        office_route_from_envelope=_office_route_from_envelope,
    )
    if route is None and allow_route_replanning:
        route = resolve_office_route_with_compat_fallback(
            message=message,
            route_envelope=route_envelope,
            prior_turns=prior_turns,
            pending_send=pending_send,
            pending_calendar_event=pending_calendar_event,
            pending_reminder=pending_reminder,
            latest_office_action=latest_office_action,
            is_confirmation_only=is_confirmation_only,
            office_route_from_envelope=_office_route_from_envelope,
            plan_office_route=plan_office_route,
            looks_like_cancel_send=_looks_like_cancel_send,
            looks_like_confirm_send=_looks_like_confirm_send,
            looks_like_cancel_calendar_event=_looks_like_cancel_calendar_event,
            looks_like_confirm_calendar_event=_looks_like_confirm_calendar_event,
            looks_like_cancel_reminder=_looks_like_cancel_reminder,
            looks_like_confirm_reminder=_looks_like_confirm_reminder,
            looks_like_email_triage_request=_looks_like_email_triage_request,
            looks_like_draft_reply_request=_looks_like_draft_reply_request,
            normalize=_normalize,
            looks_like_drive_summary_request=_looks_like_drive_summary_request,
            looks_like_calendar_agenda_request=_looks_like_calendar_agenda_request,
            looks_like_followup_draft_reply=_looks_like_followup_draft_reply,
            looks_like_followup_detail=_looks_like_followup_detail,
            extract_create_calendar_request=_extract_create_calendar_request,
            extract_reminder_request=_extract_reminder_request,
            looks_like_daily_brief_request=_looks_like_daily_brief_request,
            extract_email_stats_request=_extract_email_stats_request,
            extract_email_triage_request=_extract_email_triage_request,
            extract_calendar_agenda_request=_extract_calendar_agenda_request,
            extract_meeting_notes_request=_extract_meeting_notes_request,
            extract_document_compose_request=_extract_document_compose_request,
            extract_meeting_prep_request=_extract_meeting_prep_request,
            extract_drive_summary_request=_extract_drive_summary_request,
            extract_draft_reply_request=_extract_draft_reply_request,
            extract_send_email_request=_extract_send_email_request,
            extract_open_email_ui_request=_extract_open_email_ui_request,
            extract_compose_email_ui_request=_extract_compose_email_ui_request,
        )

    if route is None:
        return None

    composite_result = await maybe_handle_office_composite_route(
        route=route,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        office_module=office_module,
        latest_office_action=latest_office_action,
        context_scope=context_scope,
        allow_external_skill_repo=allow_external_skill_repo,
        event_emitter=event_emitter,
        trace_span=trace_span,
        invoke_office_skill_with_fallback=_invoke_office_skill_with_fallback,
        execute_external_office_mail_skill=_execute_external_office_mail_skill,
        execute_external_office_calendar_skill=_execute_external_office_calendar_skill,
        office_result_content=_office_result_content,
        finalize_office_turn=_finalize_office_turn,
    )
    if composite_result is not None:
        return composite_result

    skill_result = await maybe_handle_office_skill_route(
        route=route,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        office_module=office_module,
        context_scope=context_scope,
        allow_external_skill_repo=allow_external_skill_repo,
        event_emitter=event_emitter,
        trace_span=trace_span,
        invoke_office_skill_with_fallback=_invoke_office_skill_with_fallback,
        execute_external_office_mail_skill=_execute_external_office_mail_skill,
        execute_external_office_calendar_skill=_execute_external_office_calendar_skill,
        execute_external_office_reminder_skill=_execute_external_office_reminder_skill,
        execute_external_office_docs_skill=_execute_external_office_docs_skill,
        office_result_content=_office_result_content,
        finalize_office_turn=_finalize_office_turn,
    )
    if skill_result is not None:
        return skill_result

    action_result = await maybe_handle_office_action_route(
        route=route,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        history=history,
        kb=kb,
        memory_module=memory_module,
        settings=settings,
        office_module=office_module,
        latest_office_action=latest_office_action,
        context_scope=context_scope,
        allow_external_skill_repo=allow_external_skill_repo,
        event_emitter=event_emitter,
        trace_span=trace_span,
        execute_browser_open_url_async=execute_browser_open_url_async,
        invoke_office_skill_with_fallback=_invoke_office_skill_with_fallback,
        execute_external_office_mail_skill=_execute_external_office_mail_skill,
        office_result_content=_office_result_content,
        finalize_office_turn=_finalize_office_turn,
        select_office_item=_select_office_item,
        format_office_item_detail=_format_office_item_detail,
    )
    if action_result is not None:
        return action_result

    return None
