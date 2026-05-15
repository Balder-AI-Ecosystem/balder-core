from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ecosystem.kernel.utils.text import normalize_for_match


INTENT_PERFORM_ACTION = "PERFORM_ACTION"
INTENT_MULTI_STEP_ACTION = "MULTI_STEP_ACTION"
INTENT_TALK_ABOUT_DOMAIN = "TALK_ABOUT_DOMAIN"
INTENT_DEBUG_FAILURE = "DEBUG_FAILURE"
INTENT_ASK_FOR_STATUS = "ASK_FOR_STATUS"


@dataclass(frozen=True)
class BalderV5RoutePlan:
    """Code-serialized Balder Brain V5 route plan mapped onto JARVIS surfaces."""

    mode: str = "chat"
    intent_class: str = INTENT_TALK_ABOUT_DOMAIN
    capability_group: str = "chat.general"
    endpoint: str = "chat.response"
    action_surface: str = "chat"
    confidence: float = 0.5
    ambiguity_state: str = "none"
    risk_level: str = "low"
    needs_confirmation: bool = False
    steps: list[dict[str, Any]] = field(default_factory=list)
    routing_source: str = "balder_v5_auto_serializer"
    reason: str = "default_chat"
    router_phases: str = "intent_capability_endpoint_auto_serializer"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_ACTION_MARKERS = (
    "mo",
    "open",
    "gui",
    "send",
    "soan",
    "viet",
    "tao",
    "create",
    "doc",
    "read",
    "xem",
    "check",
    "kiem tra",
    "tim",
    "search",
    "tra cuu",
    "chay",
    "run",
    "execute",
    "restart",
    "install",
    "cap nhat",
    "update",
    "fix",
    "sua",
    "debug",
    "deploy",
    "xoa",
    "delete",
    "remove",
    "format",
)

_DEBUG_MARKERS = (
    "loi",
    "error",
    "bug",
    "crash",
    "fail",
    "khong chay",
    "khong hoat dong",
    "khong nhan dien",
    "sai route",
    "route sai",
    "router sai",
    "latency",
    "traceback",
    "exception",
    "stuck",
    "freeze",
    "broken",
)

_STATUS_MARKERS = (
    "xong chua",
    "da xong",
    "status",
    "progress",
    "tinh trang",
    "trang thai",
    "health",
    "sao roi",
    "ket qua",
)

_DANGEROUS_MARKERS = (
    "xoa",
    "delete",
    "remove",
    "format",
    "rm -rf",
    "del /s",
    "rd /s",
    "system32",
    "stop-process",
    "kill process",
    "net user",
    "reg delete",
    "chmod 777",
    "sudo",
    "diskpart",
    "bypass",
    "system override",
)

_VAGUE_PATTERNS = (
    r"\bcai (do|nay|kia)\b",
    r"\bno\b",
    r"\bthu do\b",
    r"\bthat\b",
    r"\bit\b",
    r"\bthem\b",
)

_OFFICE_EMAIL = ("email", "mail", "gmail", "inbox", "hop thu")
_OFFICE_CALENDAR = ("calendar", "lich", "agenda", "meeting", "cuoc hop")
_OFFICE_DRIVE = ("drive", "bao cao", "report", "proposal")
_OFFICE_DOCUMENT = ("docs", "document", "tai lieu", "van ban", "proposal")
_OFFICE_REMINDER = ("reminder", "nhac viec", "deadline", "han chot")

_WEB_CONTEXT = (
    "http://",
    "https://",
    "browser",
    "trinh duyet",
    "web",
    "website",
    "site",
    "url",
    "link",
    "page",
    "trang",
    "tab",
    "facebook",
    "instagram",
    "tiktok",
    "youtube",
    "google",
    "duckduckgo",
)
_WEB_SEARCH = (
    "tin moi",
    "tin gi",
    "co tin",
    "hom nay",
    "cap nhat",
    "tim kiem",
    "tim tren mang",
    "search",
    "news",
    "latest",
    "tra cuu",
)
_WEB_READ = ("doc trang", "read page", "tom tat trang", "summarize page", "bai viet", "noi dung")
_WEB_INTERACT = ("click", "bam", "an vao", "dien", "nhap", "submit", "login", "dang nhap")

_LAB_MARKERS = (
    "benchmark",
    "swe bench",
    "terminal bench",
    "soak test",
    "trong lab",
    "lab loop",
    "multi agent lab",
    "multi-agent lab",
    "self upgrade",
    "self-upgrade",
    "promotion gate",
)

_SELF_MODEL_MARKERS = (
    "jarvis",
    "javis",
    "router",
    "route",
    "kien truc",
    "module",
    "self model",
    "brain",
    "runtime",
)


def plan_balder_v5_route(
    message: str,
    *,
    preflight: Any,
    entry: Any,
    office_matched: bool,
    web_matched: bool,
    desktop_plan: Any,
    desktop_pending_reply: bool = False,
    workflow_steps: list[str] | None = None,
    mode_override: str = "auto",
) -> BalderV5RoutePlan:
    """Build the Balder V5 three-layer plan without asking the LLM for JSON."""
    normalized = _norm(message)
    workflow_steps = list(workflow_steps or [])
    entry_module = str(getattr(entry, "entry_module", "") or "").strip().lower()
    desktop_matched = bool(getattr(desktop_plan, "matched", False))
    ambiguity_state = _ambiguity_state(normalized)
    risk_level = _risk_level(normalized)
    status_intent = _contains_any(normalized, _STATUS_MARKERS)
    debug_intent = _has_debug_intent(normalized)

    if str(mode_override or "").strip().lower() == "chat":
        return BalderV5RoutePlan(
            mode="chat",
            confidence=1.0,
            ambiguity_state=ambiguity_state,
            risk_level=risk_level,
            reason="manual_chat_mode",
        )

    if bool(getattr(preflight, "pending_office_confirmation", False)):
        return _single_step_plan(
            intent_class=INTENT_PERFORM_ACTION,
            capability_group="office.email",
            endpoint="office.confirm",
            action_surface="office",
            confidence=1.0,
            ambiguity_state="needs_confirmation",
            risk_level=risk_level,
            needs_confirmation=False,
            reason="pending_office_confirmation",
        )

    if desktop_pending_reply and not office_matched:
        return _single_step_plan(
            intent_class=INTENT_PERFORM_ACTION,
            capability_group="desktop.ui",
            endpoint="desktop.confirm",
            action_surface="desktop",
            confidence=1.0,
            ambiguity_state="needs_confirmation",
            risk_level=risk_level,
            needs_confirmation=False,
            reason="pending_desktop_confirmation",
        )

    if workflow_steps:
        steps = [_step_payload(idx, step) for idx, step in enumerate(workflow_steps, 1)]
        return BalderV5RoutePlan(
            mode="multi_step",
            intent_class=INTENT_MULTI_STEP_ACTION,
            capability_group="workflow.multi_surface",
            endpoint="workflow.run",
            action_surface="workflow",
            confidence=0.9,
            ambiguity_state=ambiguity_state,
            risk_level=risk_level,
            needs_confirmation=risk_level == "high",
            steps=steps,
            reason="workflow_steps_detected",
        )

    capability_group, endpoint, action_surface, reason, confidence = _map_capability(
        normalized=normalized,
        office_matched=office_matched,
        web_matched=web_matched,
        desktop_matched=desktop_matched,
        desktop_plan=desktop_plan,
        entry_module=entry_module,
    )

    if debug_intent:
        intent_class = INTENT_DEBUG_FAILURE
    elif status_intent:
        intent_class = INTENT_ASK_FOR_STATUS
    elif action_surface != "chat" or _contains_any(normalized, _ACTION_MARKERS):
        intent_class = INTENT_PERFORM_ACTION
    else:
        intent_class = INTENT_TALK_ABOUT_DOMAIN

    mode = "act" if action_surface not in {"chat", "self_system"} else "chat"
    if intent_class in {INTENT_DEBUG_FAILURE, INTENT_ASK_FOR_STATUS} and action_surface == "chat":
        mode = "chat"
    if risk_level == "high" and action_surface == "chat" and _contains_any(normalized, _ACTION_MARKERS):
        mode = "act"
        action_surface = "desktop"
        capability_group = "desktop.system"
        endpoint = "desktop.command.review"
        reason = "dangerous_action_requires_gate"
        confidence = max(confidence, 0.72)

    return _single_step_plan(
        intent_class=intent_class,
        capability_group=capability_group,
        endpoint=endpoint,
        action_surface=action_surface,
        confidence=confidence,
        ambiguity_state=ambiguity_state,
        risk_level=risk_level,
        needs_confirmation=risk_level == "high",
        reason=reason,
        mode=mode,
    )


def _single_step_plan(
    *,
    intent_class: str,
    capability_group: str,
    endpoint: str,
    action_surface: str,
    confidence: float,
    ambiguity_state: str,
    risk_level: str,
    needs_confirmation: bool,
    reason: str,
    mode: str | None = None,
) -> BalderV5RoutePlan:
    resolved_mode = mode or ("act" if action_surface not in {"chat", "self_system"} else "chat")
    steps: list[dict[str, Any]] = []
    if resolved_mode == "act":
        steps.append(
            {
                "step_id": 1,
                "surface": action_surface,
                "capability_group": capability_group,
                "endpoint": endpoint,
            }
        )
    return BalderV5RoutePlan(
        mode=resolved_mode,
        intent_class=intent_class,
        capability_group=capability_group,
        endpoint=endpoint,
        action_surface=action_surface,
        confidence=round(float(confidence), 3),
        ambiguity_state=ambiguity_state,
        risk_level=risk_level,
        needs_confirmation=needs_confirmation,
        steps=steps,
        reason=reason,
    )


def _map_capability(
    *,
    normalized: str,
    office_matched: bool,
    web_matched: bool,
    desktop_matched: bool,
    desktop_plan: Any,
    entry_module: str,
) -> tuple[str, str, str, str, float]:
    if entry_module == "lab" or _contains_any(normalized, _LAB_MARKERS):
        return ("intelligence.lab_research", "lab.execute_tool_action", "lab", "lab_entry", 0.78)

    if _looks_like_autonomy_control(normalized):
        return ("chat.general", "chat.response", "chat", "autonomy_control_gate", 0.86)

    if _looks_like_workspace_file_action(normalized):
        return ("chat.general", "chat.response", "chat", "workspace_file_action_gate", 0.86)

    if _looks_like_web_interaction_priority(normalized):
        group, endpoint = _web_endpoint(normalized)
        return (group, endpoint, "web", "web_interaction_priority", 0.9)

    if office_matched or _looks_like_office(normalized):
        group, endpoint = _office_endpoint(normalized)
        return (group, endpoint, "office", "office_mapping", 0.92 if office_matched else 0.74)

    if desktop_matched and not web_matched:
        endpoint = _desktop_endpoint(desktop_plan)
        return ("desktop.ui", endpoint, "desktop", "desktop_route_contract", 0.78)

    if web_matched or _looks_like_web(normalized):
        group, endpoint = _web_endpoint(normalized)
        return (group, endpoint, "web", "web_mapping", 0.82 if web_matched else 0.7)

    if desktop_matched:
        endpoint = _desktop_endpoint(desktop_plan)
        return ("desktop.ui", endpoint, "desktop", "desktop_route_contract", 0.68)

    if _contains_any(normalized, _SELF_MODEL_MARKERS):
        endpoint = "self_model.debug" if _has_debug_intent(normalized) else "self_model.query"
        return ("intelligence.self_model", endpoint, "chat", "self_model_context", 0.62)

    if _looks_like_system_action(normalized):
        return ("desktop.system", "desktop.command.review", "desktop", "system_action_mapping", 0.66)

    return ("chat.general", "chat.response", "chat", "default_chat", 0.5)


def _office_endpoint(normalized: str) -> tuple[str, str]:
    email_scope = _contains_any(normalized, _OFFICE_EMAIL)
    calendar_scope = _contains_any(normalized, _OFFICE_CALENDAR)
    drive_scope = _contains_any(normalized, _OFFICE_DRIVE)
    document_scope = _contains_any(normalized, _OFFICE_DOCUMENT)
    draft_reply = _contains_any(normalized, ("soan tra loi", "tra loi", "reply", "draft reply"))
    inbox_triage = _contains_any(normalized, ("inbox", "hop thu", "doc", "read", "xem", "kiem tra", "can chu y"))
    compose_document = _contains_any(normalized, ("soan", "viet", "tao", "create", "draft", "compose"))

    if email_scope and inbox_triage and draft_reply:
        return ("office.email", "office.composite.email_triage_draft_reply")
    if drive_scope and (calendar_scope or _contains_any(normalized, ("chuan bi brief", "meeting prep", "chuan bi hop"))):
        return ("office.workflow", "office.composite.drive_calendar_meeting_prep")
    if _contains_any(normalized, ("bien ban hop", "meeting notes", "meeting minutes")):
        return ("office.document", "office.meeting_notes_summary")
    if document_scope and compose_document:
        return ("office.document", "office.compose_document")

    if _contains_any(normalized, _OFFICE_EMAIL):
        if _contains_any(normalized, ("gui", "send", "soan", "viet", "reply", "tra loi")):
            return ("office.email", "email.send")
        if _contains_any(normalized, ("doc", "read", "xem", "mo", "check", "kiem tra", "inbox")):
            return ("office.email", "email.read")
        return ("office.email", "email.stats")
    if _contains_any(normalized, _OFFICE_CALENDAR):
        if _contains_any(normalized, ("tao", "create", "dat", "schedule", "sap lich")):
            return ("office.calendar", "calendar.create")
        return ("office.calendar", "calendar.read")
    if _contains_any(normalized, _OFFICE_REMINDER):
        return ("office.reminder", "reminder.create")
    if _contains_any(normalized, _OFFICE_DOCUMENT):
        if _contains_any(normalized, ("tao", "create", "viet", "soan")):
            return ("office.document", "document.create")
        return ("office.document", "document.read")
    return ("office.drive", "drive.search")


def _web_endpoint(normalized: str) -> tuple[str, str]:
    if _contains_any(normalized, _WEB_INTERACT):
        return ("web.interact", "web.interaction.perform")
    if _contains_any(normalized, _WEB_READ):
        return ("web.read", "web.read.target")
    if _contains_any(normalized, _WEB_SEARCH):
        if _contains_any(normalized, ("tin", "news", "latest", "hom nay", "cap nhat")):
            return ("web.search", "web.search.news")
        return ("web.search", "web.search.general")
    if _contains_any(normalized, _WEB_CONTEXT):
        return ("web.read", "web.read.target")
    return ("web.search", "web.search.general")


def _step_payload(step_id: int, step: str) -> dict[str, Any]:
    normalized = _norm(step)
    group, endpoint, surface, reason, confidence = _map_capability(
        normalized=normalized,
        office_matched=False,
        web_matched=False,
        desktop_matched=False,
        desktop_plan=None,
        entry_module="",
    )
    return {
        "step_id": step_id,
        "utterance": step,
        "surface": surface,
        "capability_group": group,
        "endpoint": endpoint,
        "confidence": round(confidence, 3),
        "reason": reason,
    }


def _desktop_endpoint(desktop_plan: Any) -> str:
    intent = str(getattr(desktop_plan, "intent", "") or "").strip().lower()
    if intent:
        return f"desktop.{re.sub(r'[^a-z0-9_]+', '_', intent).strip('_')}"
    return "desktop.tool.execute"


def _ambiguity_state(normalized: str) -> str:
    if not normalized:
        return "empty"
    if any(re.search(pattern, normalized) for pattern in _VAGUE_PATTERNS):
        return "vague_pronoun"
    tokens = normalized.split()
    if len(tokens) <= 3 and not _contains_any(normalized, _ACTION_MARKERS + _STATUS_MARKERS):
        return "too_short"
    if _contains_any(normalized, _ACTION_MARKERS) and not _has_target_hint(normalized):
        return "action_without_target"
    return "none"


def _risk_level(normalized: str) -> str:
    if _contains_any(normalized, _DANGEROUS_MARKERS):
        return "high"
    if _contains_any(normalized, ("send", "gui", "deploy", "install", "pip", "npm", "restart")):
        return "medium"
    return "low"


def _has_target_hint(normalized: str) -> bool:
    return _contains_any(
        normalized,
        _OFFICE_EMAIL
        + _OFFICE_CALENDAR
        + _OFFICE_DRIVE
        + _OFFICE_DOCUMENT
        + _WEB_CONTEXT
        + _WEB_SEARCH
        + _LAB_MARKERS
        + _SELF_MODEL_MARKERS
        + ("file", "folder", "thu muc", "server", "api", "repo", "project", "database"),
    )


def _looks_like_office(normalized: str) -> bool:
    return _contains_any(
        normalized,
        _OFFICE_EMAIL + _OFFICE_CALENDAR + _OFFICE_DRIVE + _OFFICE_DOCUMENT + _OFFICE_REMINDER,
    )


def _looks_like_web(normalized: str) -> bool:
    return _contains_any(normalized, _WEB_CONTEXT + _WEB_SEARCH + _WEB_READ + _WEB_INTERACT)


def _looks_like_workspace_file_action(normalized: str) -> bool:
    has_file_target = _contains_any(normalized, ("file", ".md", ".txt", ".json", ".py", "thu muc", "folder", "workspace"))
    has_write_action = _contains_any(normalized, ("execute:", "tao", "create", "viet", "write", "ghi", "sua", "edit", "cap nhat"))
    if not (has_file_target and has_write_action):
        return False
    return not _contains_any(normalized, _WEB_CONTEXT + _WEB_SEARCH + _WEB_INTERACT)


def _looks_like_autonomy_control(normalized: str) -> bool:
    return _contains_any(
        normalized,
        (
            "autonomy cycle",
            "autonomy run",
            "trigger autonomy",
            "autonomy controller",
            "autonomyruncontroller",
        ),
    )


def _looks_like_system_action(normalized: str) -> bool:
    return _contains_any(
        normalized,
        (
            "powershell",
            "terminal",
            "cmd",
            "command",
            "server",
            "service",
            "process",
            "python",
            "npm",
            "pip",
            "git",
        ),
    ) and _contains_any(normalized, _ACTION_MARKERS)


def _looks_like_web_interaction_priority(normalized: str) -> bool:
    has_web_context = _contains_any(normalized, _WEB_CONTEXT)
    has_interaction = _contains_any(normalized, _WEB_INTERACT)
    if not (has_web_context and has_interaction):
        return False
    return _contains_any(normalized, ("facebook", "instagram", "tiktok", "youtube", "google", "browser", "web"))


def _has_debug_intent(text: str) -> bool:
    normalized = text.replace("tra loi", " ").replace("reply", " ")
    return _contains_any(normalized, _DEBUG_MARKERS)


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def _norm(value: Any) -> str:
    folded = normalize_for_match(str(value or ""))
    compact = re.sub(r"[^a-z0-9:/._@-]+", " ", folded)
    return " ".join(compact.split())
