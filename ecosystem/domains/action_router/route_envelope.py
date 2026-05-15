from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class RouteEnvelope:
    intent_class: str = "TALK_ABOUT_DOMAIN"
    action_surface: str = "chat"
    capability_group: str = "chat.general"
    endpoint: str = "chat.response"
    arguments: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0
    constraints: dict[str, Any] = field(default_factory=dict)
    risk_level: str = "low"
    needs_confirmation: bool = False
    requires_execution: bool = False
    blocked_reason: str = ""
    routing_source: str = "route_envelope"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_URL_RE = re.compile(r"https?://[^\s)>\]\"']+", re.IGNORECASE)


def build_route_envelope(*, message: str, balder_plan: dict[str, Any]) -> RouteEnvelope:
    """Convert Balder/JARVIS route metadata into the single executor contract."""
    constraints = _extract_constraints(message)
    plan = dict(balder_plan or {})
    surface = str(plan.get("action_surface") or "chat").strip().lower() or "chat"
    group = str(plan.get("capability_group") or "chat.general").strip().lower() or "chat.general"
    endpoint = str(plan.get("endpoint") or "chat.response").strip().lower() or "chat.response"
    routing_source = str(plan.get("reason") or plan.get("routing_source") or "route_envelope")

    if constraints.get("forbidden_email_send") and _mentions_calendar(message):
        surface = "office"
        group = "office.calendar"
        endpoint = "calendar.read"
        routing_source = "route_envelope"
    elif constraints.get("forbidden_email_send") and _is_email_send(group, endpoint):
        return _blocked(
            plan,
            constraints=constraints,
            reason="Route requested email send, but user explicitly forbade sending email.",
        )

    if _looks_like_lab_sandbox(message):
        surface = "lab"
        group = "lab.sandbox"
        endpoint = "lab.sandbox.run"
        routing_source = "route_envelope"

    if surface == "web":
        url = _extract_url(message)
        if url and _wants_target_read(message):
            group = "web.read"
            endpoint = "web.read.target"
            routing_source = "route_envelope"
    if surface == "office" and group == "office.calendar" and endpoint == "calendar.read":
        endpoint = "office.calendar_agenda"
    elif surface == "office" and group == "office.email" and endpoint == "email.send":
        endpoint = "office.send_email"
    elif surface == "office" and group == "office.email" and endpoint == "email.read":
        endpoint = "office.email_triage"
    elif surface == "office" and group == "office.email" and endpoint == "email.stats":
        endpoint = "office.email_stats_today"
    elif surface == "web" and endpoint == "web.search.general":
        endpoint = "web.search.news"

    return RouteEnvelope(
        intent_class=str(plan.get("intent_class") or "TALK_ABOUT_DOMAIN"),
        action_surface=surface,
        capability_group=group,
        endpoint=endpoint,
        arguments=_arguments_for(message, surface=surface, endpoint=endpoint),
        confidence=float(plan.get("confidence") or 0.0),
        constraints=constraints,
        risk_level=str(plan.get("risk_level") or "low"),
        needs_confirmation=bool(plan.get("needs_confirmation")),
        requires_execution=surface not in {"chat", "self_system"},
        routing_source=routing_source,
    )


def _blocked(plan: dict[str, Any], *, constraints: dict[str, Any], reason: str) -> RouteEnvelope:
    return RouteEnvelope(
        intent_class=str(plan.get("intent_class") or "PERFORM_ACTION"),
        action_surface="blocked",
        capability_group=str(plan.get("capability_group") or ""),
        endpoint="route.blocked",
        confidence=float(plan.get("confidence") or 0.0),
        constraints=constraints,
        risk_level=str(plan.get("risk_level") or "low"),
        needs_confirmation=False,
        requires_execution=False,
        blocked_reason=reason,
        routing_source="route_envelope_constraint",
    )


def _extract_constraints(message: str) -> dict[str, Any]:
    normalized = _norm(message)
    forbidden_email_send = any(
        marker in normalized
        for marker in (
            "do not send email",
            "dont send email",
            "don't send email",
            "khong gui email",
            "khong gui mail",
            "khong duoc gui email",
            "khong duoc gui mail",
        )
    )
    return {"forbidden_email_send": forbidden_email_send}


def _arguments_for(message: str, *, surface: str, endpoint: str) -> dict[str, Any]:
    if surface == "web" and endpoint == "web.read.target":
        url = _extract_url(message)
        return {"target_hint": url, "question": str(message or "").strip()} if url else {"question": str(message or "").strip()}
    if surface == "web" and endpoint == "web.search.news":
        return {"query": str(message or "").strip()}
    if surface == "office" and endpoint == "office.calendar_agenda":
        return {
            "calendar_id": "primary",
            "days_ahead": _extract_days_ahead(message),
            "max_results": _extract_count(message, default=5, maximum=10),
        }
    return {}


def _extract_url(message: str) -> str:
    match = _URL_RE.search(str(message or ""))
    if match is None:
        return ""
    return match.group(0).rstrip(".,;")


def _extract_count(message: str, *, default: int, maximum: int) -> int:
    match = re.search(r"\b(?P<count>\d{1,2})\b", str(message or ""))
    if match is None:
        return default
    try:
        return max(1, min(int(match.group("count")), maximum))
    except ValueError:
        return default


def _extract_days_ahead(message: str) -> int:
    normalized = _norm(message)
    if "next 1 day" in normalized or "today" in normalized or "hom nay" in normalized:
        return 1
    if "tomorrow" in normalized or "ngay mai" in normalized:
        return 2
    return 1


def _is_email_send(group: str, endpoint: str) -> bool:
    return group == "office.email" and endpoint in {"email.send", "office.send_email"}


def _mentions_calendar(message: str) -> bool:
    normalized = _norm(message)
    return any(marker in normalized for marker in ("calendar", "agenda", "lich", "meeting", "cuoc hop"))


def _looks_like_lab_sandbox(message: str) -> bool:
    normalized = _norm(message)
    return ("lab" in normalized or "sandbox" in normalized) and any(
        marker in normalized
        for marker in ("smoke command", "verify artifact", "sandbox", "run a lab", "lab sandbox")
    )


def _wants_target_read(message: str) -> bool:
    normalized = _norm(message)
    return any(marker in normalized for marker in ("fetch", "read", "summarize", "tom tat", "analyze"))


def _norm(message: str) -> str:
    text = " ".join(str(message or "").strip().lower().split())
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    ).replace("đ", "d")
