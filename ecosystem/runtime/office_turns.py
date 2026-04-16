from __future__ import annotations

import asyncio
import re
import unicodedata
from typing import Any

from ecosystem.cognition.intent import IntentDecision
from ecosystem.observability.events import emit_event
from ecosystem.observability.tracing import trace_span
from ecosystem.office import OfficeAssistantModule
from ecosystem.office.context import normalize_context_scope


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


def _looks_like_send_email_request(message: str) -> bool:
    normalized = _normalize(message)
    has_email = _EMAIL_PATTERN.search(str(message or "")) is not None
    has_verb = any(token in normalized for token in _SEND_INTENT_TOKENS)
    has_mail_noun = "mail" in normalized or "email" in normalized
    return has_email and has_verb and has_mail_noun


def _looks_like_draft_reply_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _DRAFT_INTENT_PHRASES)


def _looks_like_daily_brief_request(message: str) -> bool:
    normalized = _normalize(message)
    return any(phrase in normalized for phrase in _DAILY_BRIEF_PHRASES)


def _looks_like_email_triage_request(message: str) -> bool:
    normalized = _normalize(message)
    if any(phrase in normalized for phrase in _EMAIL_TRIAGE_HINTS):
        return True
    return ("email" in normalized or "mail" in normalized) and any(
        token in normalized for token in ("kiem tra", "xem", "tom tat", "inbox")
    )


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
    return any(phrase in normalized for phrase in _DOCUMENT_COMPOSE_HINTS)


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
    return bool(is_confirmation_only(message) or any(normalized.startswith(item) for item in _CONFIRM_SEND_PATTERNS))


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
    assistant_meta = {
        "mode": intent.mode,
        "intent": intent.intent,
        "control_mode": "chat",
        "action": action,
        "reasoning_would_escalate": False,
        "reasoning_escalation_reason": "not_needed",
        "reasoning_target_role": "planner_reasoner",
        "reasoning_advisory_used": False,
        "session_id": session_id or "default",
        "turn_note": turn_note,
        "office_action": office_detail,
        "pending_action": pending_action,
    }
    memory_module.save_history_message(history, "assistant", content, meta=assistant_meta)
    emit_event(
        "turn_completed",
        {
            "message": message,
            "mode": intent.mode,
            "control_mode": "chat",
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
            "intent_confidence_score": 1.0,
            "knowledge_conflict_score": memory_module.knowledge_conflict_score(kb),
            "answer_confidence_mode": grounding_contract.get("mode"),
            "answer_confidence_score": grounding_contract.get("confidence"),
        },
    )
    return {
        "content": content,
        "model": "office_assistant",
        "mode": intent.mode,
        "control_mode": "chat",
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
        "grounding": grounding_contract,
        "knowledge_hits": [],
        "office_action": office_detail,
    }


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
    event_emitter=emit_event,
) -> dict[str, Any] | None:
    emit_event = event_emitter
    if _looks_like_benchmark_message(message):
        return None
    office_module = office_module or OfficeAssistantModule(
        state_dir=settings.state_dir,
        outputs_dir=settings.outputs_dir,
    )
    context_scope = _office_context_scope(session_id)
    pending_send = _latest_office_pending_send(prior_turns)
    pending_calendar_event = _latest_office_pending_calendar_event(prior_turns)
    pending_reminder = _latest_office_pending_reminder(prior_turns)

    if pending_send and _looks_like_cancel_send(message):
        office_detail = {
            "status": "cancelled",
            "detail": "Pending office email send was cancelled.",
            "pending_action": pending_send,
        }
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(office_detail, mode="send_cancelled"),
            action="office_send_email_cancelled",
            office_detail=office_detail,
            pending_action={"control_mode": "office", "action": "send_email_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_send and _looks_like_confirm_send(message, is_confirmation_only):
        with trace_span("office_send_email", label="Office Send Email"):
            emit_event(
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="send_confirmed"),
            action="office_send_email_confirmed",
            office_detail=payload,
            pending_action={"control_mode": "office", "action": "send_email_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_calendar_event and _looks_like_cancel_calendar_event(message):
        office_detail = {
            "status": "cancelled",
            "detail": "Pending office calendar event creation was cancelled.",
            "pending_action": pending_calendar_event,
        }
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(office_detail, mode="calendar_event_cancelled"),
            action="office_create_calendar_event_cancelled",
            office_detail=office_detail,
            pending_action={"control_mode": "office", "action": "create_calendar_event_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_calendar_event and _looks_like_confirm_calendar_event(message, is_confirmation_only):
        with trace_span("office_create_calendar_event", label="Office Create Calendar Event"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_CREATE_CALENDAR_EVENT",
                    "message": f"Creating confirmed calendar event {pending_calendar_event.get('summary')}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.create_calendar_event,
                summary=str(pending_calendar_event.get("summary") or ""),
                start=str(pending_calendar_event.get("start") or ""),
                end=str(pending_calendar_event.get("end") or ""),
                description=str(pending_calendar_event.get("description") or ""),
                location=str(pending_calendar_event.get("location") or ""),
                attendees=list(pending_calendar_event.get("attendees") or []),
                calendar_id=str(pending_calendar_event.get("calendar_id") or "primary"),
                confirmed=True,
                context_scope=context_scope,
                evidence_artifacts=[
                    dict(item) for item in list(pending_calendar_event.get("evidence_artifacts") or []) if isinstance(item, dict)
                ],
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="calendar_event_confirmed"),
            action="office_create_calendar_event_confirmed",
            office_detail=payload,
            pending_action={"control_mode": "office", "action": "create_calendar_event_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_reminder and _looks_like_cancel_reminder(message):
        office_detail = {
            "status": "cancelled",
            "detail": "Pending office reminder was cancelled.",
            "pending_action": pending_reminder,
        }
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(office_detail, mode="reminder_cancelled"),
            action="office_create_reminder_cancelled",
            office_detail=office_detail,
            pending_action={"control_mode": "office", "action": "create_reminder_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    if pending_reminder and _looks_like_confirm_reminder(message, is_confirmation_only):
        with trace_span("office_create_reminder", label="Office Create Reminder"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_CREATE_REMINDER",
                    "message": f"Creating confirmed reminder {pending_reminder.get('title')}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.create_reminder,
                title=str(pending_reminder.get("title") or ""),
                due_at=str(pending_reminder.get("due_at") or ""),
                priority=str(pending_reminder.get("priority") or "normal"),
                source=str(pending_reminder.get("source") or "chat"),
                confirmed=True,
                context_scope=context_scope,
                evidence_artifacts=[
                    dict(item) for item in list(pending_reminder.get("evidence_artifacts") or []) if isinstance(item, dict)
                ],
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="reminder_confirmed"),
            action="office_create_reminder_confirmed",
            office_detail=payload,
            pending_action={"control_mode": "office", "action": "create_reminder_confirmation", "status": "cleared"},
            event_emitter=event_emitter,
        )

    latest_office_action = _latest_office_action(prior_turns)
    if latest_office_action and _looks_like_followup_draft_reply(message):
        selected = _select_office_item(latest_office_action, message, kind="email")
        if selected is not None:
            _, selected_item = selected
            message_id = str(selected_item.get("id") or selected_item.get("message_id") or "").strip()
            if message_id:
                with trace_span("office_draft_reply", label="Office Draft Reply Follow-up"):
                    emit_event(
                        "progress",
                        {
                            "step": "OFFICE_DRAFT_REPLY",
                            "message": f"Drafting office reply from previous context for message {message_id}.",
                        },
                    )
                    payload = await asyncio.to_thread(
                        office_module.draft_reply,
                        message_id=message_id,
                        instruction="",
                        tone="professional",
                        context_scope=context_scope,
                        timeout_seconds=20,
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
                payload["source_action"] = str(latest_office_action.get("workflow") or latest_office_action.get("action") or "")
                payload["selected_item"] = selected_item
                return _finalize_office_turn(
                    history=history,
                    kb=kb,
                    memory_module=memory_module,
                    message=message,
                    session_id=session_id,
                    turn_note=turn_note,
                    content=_office_result_content(payload, mode="draft_reply"),
                    action="office_draft_reply",
                    office_detail=payload,
                    pending_action=pending_action,
                    event_emitter=event_emitter,
                )

    if latest_office_action and _looks_like_followup_detail(message):
        selected = _select_office_item(latest_office_action, message)
        if selected is not None:
            selected_index, selected_item = selected
            source_action = str(latest_office_action.get("workflow") or latest_office_action.get("action") or "")
            payload = {
                "status": "completed",
                "source_action": source_action,
                "selected_index": selected_index,
                "selected_item": selected_item,
                "detail": _format_office_item_detail(selected_item, index=selected_index, source_action=source_action),
            }
            return _finalize_office_turn(
                history=history,
                kb=kb,
                memory_module=memory_module,
                message=message,
                session_id=session_id,
                turn_note=turn_note,
                content=_office_result_content(payload, mode="followup_detail"),
                action="office_followup_detail",
                office_detail=payload,
                pending_action=None,
                event_emitter=event_emitter,
            )

    create_calendar_request = _extract_create_calendar_request(message)
    if create_calendar_request is not None:
        with trace_span("office_create_calendar_event", label="Office Create Calendar Event"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_CREATE_CALENDAR_EVENT",
                    "message": f"Preparing calendar event preview for {create_calendar_request['summary']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.create_calendar_event,
                summary=str(create_calendar_request.get("summary") or ""),
                start=str(create_calendar_request.get("start") or ""),
                end=str(create_calendar_request.get("end") or ""),
                description=str(create_calendar_request.get("description") or ""),
                location=str(create_calendar_request.get("location") or ""),
                attendees=list(create_calendar_request.get("attendees") or []),
                calendar_id=str(create_calendar_request.get("calendar_id") or "primary"),
                confirmed=False,
                context_scope=context_scope,
                timeout_seconds=20,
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="calendar_event_preview"),
            action="office_create_calendar_event",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    reminder_request = _extract_reminder_request(message)
    if reminder_request is not None:
        with trace_span("office_create_reminder", label="Office Create Reminder"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_CREATE_REMINDER",
                    "message": f"Preparing reminder preview for {reminder_request['title']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.create_reminder,
                title=str(reminder_request.get("title") or ""),
                due_at=str(reminder_request.get("due_at") or ""),
                priority=str(reminder_request.get("priority") or "normal"),
                source=str(reminder_request.get("source") or "chat"),
                confirmed=False,
                context_scope=context_scope,
                timeout_seconds=20,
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="reminder_preview"),
            action="office_create_reminder",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    daily_brief_request = {} if _looks_like_daily_brief_request(message) else None
    if daily_brief_request is not None:
        with trace_span("office_daily_brief", label="Office Daily Brief"):
            emit_event(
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="daily_brief"),
            action="office_daily_brief",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    email_stats_request = _extract_email_stats_request(message)
    if email_stats_request is not None:
        with trace_span("office_email_stats_today", label="Office Email Stats Today"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_EMAIL_STATS",
                    "message": f"Preparing office email stats for query {email_stats_request['query']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.email_stats_today,
                query=str(email_stats_request.get("query") or ""),
                max_results=int(email_stats_request.get("max_results") or 25),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="email_stats_today"),
            action="office_email_stats_today",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    email_triage_request = _extract_email_triage_request(message)
    if email_triage_request is not None:
        with trace_span("office_email_triage", label="Office Email Triage"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_EMAIL_TRIAGE",
                    "message": f"Preparing office inbox triage for query {email_triage_request['query']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.email_triage,
                query=str(email_triage_request.get("query") or ""),
                max_results=int(email_triage_request.get("max_results") or 5),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="email_triage"),
            action="office_email_triage",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    calendar_agenda_request = _extract_calendar_agenda_request(message)
    if calendar_agenda_request is not None:
        with trace_span("office_calendar_agenda", label="Office Calendar Agenda"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_CALENDAR_AGENDA",
                    "message": "Preparing office calendar agenda from chat request.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.calendar_agenda,
                calendar_id=str(calendar_agenda_request.get("calendar_id") or "primary"),
                days_ahead=int(calendar_agenda_request.get("days_ahead") or 1),
                max_results=int(calendar_agenda_request.get("max_results") or 5),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="calendar_agenda"),
            action="office_calendar_agenda",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    meeting_notes_request = _extract_meeting_notes_request(message)
    if meeting_notes_request is not None:
        with trace_span("office_meeting_notes_summary", label="Office Meeting Notes Summary"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_MEETING_NOTES_SUMMARY",
                    "message": f"Summarizing meeting notes for {meeting_notes_request['title']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.meeting_notes_summary,
                title=str(meeting_notes_request.get("title") or ""),
                transcript=str(meeting_notes_request.get("transcript") or ""),
                source=str(meeting_notes_request.get("source") or "chat"),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="meeting_notes_summary"),
            action="office_meeting_notes_summary",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    document_compose_request = _extract_document_compose_request(message)
    if document_compose_request is not None:
        with trace_span("office_compose_document", label="Office Compose Document"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_COMPOSE_DOCUMENT",
                    "message": f"Composing document draft for {document_compose_request['title']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.compose_document,
                title=str(document_compose_request.get("title") or ""),
                brief=str(document_compose_request.get("brief") or ""),
                document_type=str(document_compose_request.get("document_type") or "document"),
                audience=str(document_compose_request.get("audience") or ""),
                tone=str(document_compose_request.get("tone") or "professional"),
                source=str(document_compose_request.get("source") or "chat"),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="compose_document"),
            action="office_compose_document",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    meeting_prep_request = _extract_meeting_prep_request(message)
    if meeting_prep_request is not None:
        with trace_span("office_meeting_prep", label="Office Meeting Prep"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_MEETING_PREP",
                    "message": "Preparing meeting prep from chat request.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.meeting_prep,
                event_id=str(meeting_prep_request.get("event_id") or ""),
                calendar_id=str(meeting_prep_request.get("calendar_id") or "primary"),
                days_ahead=int(meeting_prep_request.get("days_ahead") or 7),
                context_scope=context_scope,
                timeout_seconds=20,
            )
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="meeting_prep"),
            action="office_meeting_prep",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    drive_summary_request = _extract_drive_summary_request(message)
    if drive_summary_request is not None:
        with trace_span("office_drive_summary", label="Office Drive Summary"):
            emit_event(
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="drive_summary"),
            action="office_drive_summary",
            office_detail=payload,
            pending_action=None,
            event_emitter=event_emitter,
        )

    draft_request = _extract_draft_reply_request(message)
    if draft_request is not None:
        with trace_span("office_draft_reply", label="Office Draft Reply"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_DRAFT_REPLY",
                    "message": f"Drafting office reply for message {draft_request['message_id']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.draft_reply,
                message_id=str(draft_request.get("message_id") or ""),
                instruction=str(draft_request.get("instruction") or ""),
                tone=str(draft_request.get("tone") or "professional"),
                context_scope=context_scope,
                timeout_seconds=20,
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="draft_reply"),
            action="office_draft_reply",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    send_request = _extract_send_email_request(message)
    if send_request is not None:
        with trace_span("office_send_email", label="Office Send Email"):
            emit_event(
                "progress",
                {
                    "step": "OFFICE_SEND_EMAIL",
                    "message": f"Preparing office email preview for {send_request['recipient']}.",
                },
            )
            payload = await asyncio.to_thread(
                office_module.send_email,
                recipient=str(send_request.get("recipient") or ""),
                subject=str(send_request.get("subject") or ""),
                body_text=str(send_request.get("body_text") or ""),
                confirmed=False,
                context_scope=context_scope,
                timeout_seconds=20,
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
        return _finalize_office_turn(
            history=history,
            kb=kb,
            memory_module=memory_module,
            message=message,
            session_id=session_id,
            turn_note=turn_note,
            content=_office_result_content(payload, mode="send_preview"),
            action="office_send_email",
            office_detail=payload,
            pending_action=pending_action,
            event_emitter=event_emitter,
        )

    return None
