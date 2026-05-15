from __future__ import annotations

import json
import os
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from ecosystem.config import get_settings
from ecosystem.domains.memory.navigation import NavigationMemory, _build_live_search_url


OPEN_VERBS = (
    "mo ",
    "mo\t",
    "mo\n",
    "m? ",
    "m?\t",
    "m?\n",
    "mở ",
    "open ",
    "launch ",
    "start ",
    "vao ",
    "vào ",
    "bat ",
    "bật ",
    "chay ",
    "chạy ",
)
FOCUS_PREFIXES = (
    "focus ",
    "focus window ",
    "activate window ",
    "kich hoat cua so ",
    "tap trung cua so ",
    "chuyen sang cua so ",
)
TYPE_PREFIXES = (
    "type ",
    "type text ",
    "nhap ",
    "go ",
)
CLICK_PREFIXES = (
    "click ",
    "click text ",
    "bam ",
    "nhan ",
    "click nut ",
    "bam nut ",
    "nhan nut ",
)
OBSERVE_BROWSER_MARKERS = (
    "observe current browser",
    "observe the current browser",
    "observe currently open browser",
    "observe the currently open browser",
    "observe browser page",
    "observe the browser page",
    "describe current browser",
    "describe the current browser",
    "describe currently open browser",
    "describe the currently open browser",
    "describe browser page",
    "read current browser",
    "read the current browser",
    "read currently open browser",
    "read the currently open browser",
    "read browser page",
    "what is visible",
    "currently open browser page",
    "current browser page",
    "quan sat browser",
    "quan sat trinh duyet",
    "quan sat trang",
    "quan sat page",
    "doc browser",
    "doc trinh duyet",
    "doc trang",
    "mo ta browser",
    "mo ta trinh duyet",
    "mo ta trang",
    "nhin lai man hinh",
    "nhin lai trang",
    "kiem tra man hinh",
    "xac nhan cac truong",
    "xac nhan truong da dung",
    "confirm fields",
    "verify fields",
)
IDE_KEYWORDS = {
    "vscode": ("vscode", "vs code", "visual studio code", "code"),
    "cursor": ("cursor",),
    "pycharm": ("pycharm", "pycharm professional", "pycharm community"),
    "visual_studio": ("visual studio", "vs 2022", "vs2022", "devenv"),
    "generic_ide": ("ide",),
}
SITE_ALIASES = {
    "youtube": "https://www.youtube.com",
    "yt": "https://www.youtube.com",
    "facebook": "https://www.facebook.com",
    "fb": "https://www.facebook.com",
    "messenger": "https://www.messenger.com",
    "chatgpt": "https://chatgpt.com",
    "gmail": "https://mail.google.com",
    "drive": "https://drive.google.com",
    "google drive": "https://drive.google.com",
    "docs": "https://docs.google.com",
    "google docs": "https://docs.google.com",
    "sheets": "https://sheets.google.com",
    "zalo": "https://chat.zalo.me",
    "google": "https://www.google.com",
    "gemini": "https://gemini.google.com",
    "google gemini": "https://gemini.google.com",
}
GENERIC_WEB_HINTS = (
    "web",
    "website",
    "trang web",
    "site",
    "google",
    "gemini",
    "claude",
    "chatgpt",
    "perplexity",
    "notion",
    "slack",
    "discord",
    "figma",
    "canva",
    "github",
    "gitlab",
    "facebook",
    "instagram",
    "insta",
    "tiktok",
    "youtube",
    "reddit",
    "linkedin",
    "gmail",
    "drive",
    "docs",
    "sheets",
    "calendar",
)
LOCAL_OPEN_HINTS = (
    "folder",
    "thu muc",
    "thư mục",
    "file",
    "tep",
    "tệp",
    "tap tin",
    "tập tin",
    "repo",
    "workspace",
    "project",
    "du an",
    "dự án",
    "cursor",
    "vscode",
    "vs code",
    "pycharm",
    "visual studio",
    "terminal",
    "powershell",
    "cmd",
    "notepad",
    "word",
    "excel",
    "powerpoint",
    "tai lieu",
    "tài liệu",
)
SOFT_PREFERRED_SITE_PHRASES = {
    "facebook": (
        "facebook cua minh",
        "facebook của mình",
        "fb cua minh",
        "fb của mình",
        "group hay dung",
        "group hay vao",
        "group thường dùng",
        "group thuong dung",
        "group cua minh",
        "group của mình",
    ),
    "gmail": (
        "email chinh",
        "email chính",
        "gmail chinh",
        "gmail chính",
        "mail chinh",
        "mail chính",
        "email cua minh",
        "email của mình",
    ),
    "drive": (
        "drive tai khoan chinh",
        "drive tài khoản chính",
        "drive chinh",
        "drive chính",
        "drive cua minh",
        "drive của mình",
        "drive hay dung",
        "drive thường dùng",
    ),
}
WINDOWS_BROWSER_CANDIDATES = (
    (
        "browser",
        (
            Path(os.getenv("ProgramFiles", "")) / "CocCoc" / "Browser" / "Application" / "browser.exe",
            Path(os.getenv("LOCALAPPDATA", "")) / "CocCoc" / "Browser" / "Application" / "browser.exe",
            Path(os.getenv("ProgramFiles(x86)", "")) / "CocCoc" / "Browser" / "Application" / "browser.exe",
        ),
        lambda url: ["--new-window", url],
    ),
    (
        "msedge",
        (
            Path(os.getenv("ProgramFiles(x86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.getenv("ProgramFiles", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ),
        lambda url: ["--new-window", url],
    ),
    (
        "chrome",
        (
            Path(os.getenv("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.getenv("ProgramFiles", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.getenv("ProgramFiles(x86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ),
        lambda url: ["--new-window", url],
    ),
    (
        "firefox",
        (
            Path(os.getenv("ProgramFiles", "")) / "Mozilla Firefox" / "firefox.exe",
        ),
        lambda url: ["-new-window", url],
    ),
    (
        "brave",
        (
            Path(os.getenv("LOCALAPPDATA", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
            Path(os.getenv("ProgramFiles", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        ),
        lambda url: ["--new-window", url],
    ),
)
SPECIAL_FOLDER_ALIASES = {
    "desktop": "Desktop",
    "downloads": "Downloads",
    "download": "Downloads",
    "documents": "Documents",
    "document": "Documents",
    "pictures": "Pictures",
    "music": "Music",
    "videos": "Videos",
}


@dataclass
class DesktopActionPlan:
    matched: bool = False
    intent: str = "general_chat"
    adapter_name: str | None = None
    action: str | None = None
    target: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    summary: str = ""
    detail: str = ""
    canonical_target: str = ""
    blocked_reason: str | None = None
    auto_execute: bool = False
    subject: str = ""


def route_desktop_action(message: str, *, settings=None) -> DesktopActionPlan:
    raw_message = str(message or "").strip()
    if not raw_message:
        return DesktopActionPlan()

    normalized = _normalize(raw_message)
    if normalized.startswith("jarvis, "):
        raw_message = raw_message.split(",", 1)[1].strip() or raw_message
        normalized = _normalize(raw_message)
    elif normalized.startswith("javis, "):
        raw_message = raw_message.split(",", 1)[1].strip() or raw_message
        normalized = _normalize(raw_message)
    if not _looks_like_desktop_request(normalized):
        return DesktopActionPlan()

    settings = settings or get_settings()

    registration_plan = _resolve_registration_action(raw_message, normalized, settings=settings)
    if registration_plan.matched:
        return registration_plan

    focus_plan = _resolve_focus_action(raw_message, normalized, settings=settings)
    if focus_plan.matched:
        return focus_plan

    type_plan = _resolve_type_action(raw_message, normalized, settings=settings)
    if type_plan.matched:
        return type_plan

    click_plan = _resolve_click_action(raw_message, normalized, settings=settings)
    if click_plan.matched:
        return click_plan

    observe_plan = _resolve_browser_observe_action(raw_message, normalized, settings=settings)
    if observe_plan.matched:
        return observe_plan

    browser_plan = _resolve_browser_action(raw_message, normalized, settings=settings)
    if browser_plan.matched:
        return browser_plan

    ide_plan = _resolve_ide_action(raw_message, normalized, settings=settings)
    if ide_plan.matched:
        return ide_plan

    folder_plan = _resolve_folder_action(raw_message, normalized, settings=settings)
    if folder_plan.matched:
        return folder_plan

    file_plan = _resolve_file_action(raw_message, normalized, settings=settings)
    if file_plan.matched:
        return file_plan

    return DesktopActionPlan()


def _normalize(text: str) -> str:
    lowered = text.lower().strip()
    folded = unicodedata.normalize("NFKD", lowered)
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    compact = re.sub(r"\s+", " ", plain)
    return compact.strip()


def _looks_like_open_request(normalized: str) -> bool:
    if any(normalized.startswith(verb) for verb in OPEN_VERBS):
        return True
    padded = f" {normalized} "
    polite_markers = (
        " hay mo ",
        " hay open ",
        " hay launch ",
        " hay vao ",
        " hay vào ",
        " giup toi mo ",
        " giup minh mo ",
        " ban hay mo ",
        " ban hay open ",
    )
    return any(marker in padded for marker in polite_markers)


def _looks_like_desktop_request(normalized: str) -> bool:
    if _looks_like_registration_request(normalized):
        return True
    if _looks_like_open_request(normalized):
        return True
    if _starts_with_any_prefix(normalized, FOCUS_PREFIXES):
        return True
    if _starts_with_any_prefix(normalized, TYPE_PREFIXES):
        return True
    if _starts_with_any_prefix(normalized, CLICK_PREFIXES):
        return True
    if _looks_like_browser_observe_request(normalized):
        return True
    return False


def _looks_like_browser_observe_request(normalized: str) -> bool:
    padded = f" {normalized} "
    return any(marker in padded for marker in OBSERVE_BROWSER_MARKERS)


def _looks_like_registration_request(normalized: str) -> bool:
    return any(marker in normalized for marker in ("dang ky", "đăng ký", "register", "sign up", "create account", "tao tai khoan", "tạo tài khoản"))


def _resolve_registration_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    if not _looks_like_registration_request(normalized):
        return DesktopActionPlan()
    cancel_markers = ("huy dang ky", "hủy đăng ký", "khong tao nua", "không tạo nữa", "cancel registration")
    if any(marker in normalized for marker in cancel_markers):
        return DesktopActionPlan(
            matched=True,
            intent="cancel_registration",
            summary="Cancel pending registration",
            detail="Resolved registration cancel request.",
            auto_execute=False,
            subject="registration_cancel",
        )
    target_url = _extract_url(raw_message)
    fields = _extract_registration_fields(raw_message)
    if not fields and "fixture" not in normalized and "test" not in normalized:
        return DesktopActionPlan()
    navigation_target = target_url
    if not navigation_target and ("fixture" in normalized or "test" in normalized):
        fixture_path = (settings.root_dir / "static" / "desktop-control-fixture.html").resolve()
        navigation_target = fixture_path.as_uri() if fixture_path.exists() else "registration-fixture"
    return DesktopActionPlan(
        matched=True,
        intent="registration_fill_form",
        adapter_name="browser_session",
        action="fill_form",
        target=navigation_target or None,
        parameters={
            "navigation_target": navigation_target if navigation_target.startswith(("http://", "https://", "file:")) else "",
            "window_title_hint": _registration_window_hint(target_url),
            "submit_label": "Create account",
            "stop_before_submit": True,
            "fields": fields,
        },
        summary="Fill registration form and stop before submit",
        detail="Resolved guarded registration request.",
        canonical_target=navigation_target,
        auto_execute=True,
        subject="registration_fill_form",
    )


def _extract_registration_fields(raw_message: str) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    email = _extract_key_value(raw_message, ("email", "mail"))
    if email:
        fields.append({"label": "Email", "value": email, "type": "email", "required": True})
    name = _extract_key_value(raw_message, ("name", "ten", "tên", "full name", "ho ten", "họ tên"))
    if name:
        fields.append({"label": "Full name", "value": name, "type": "text", "required": True})
    username = _extract_key_value(raw_message, ("username", "tai khoan", "tài khoản"))
    if username:
        fields.append({"label": "Username", "value": username, "type": "text", "required": False})
    password = _extract_key_value(raw_message, ("password", "pass", "mat khau", "mật khẩu"))
    if password:
        fields.append({"label": "Password", "value": password, "type": "password", "required": True})
    phone = _extract_key_value(raw_message, ("phone", "sdt", "so dien thoai", "số điện thoại"))
    if phone:
        fields.append({"label": "Phone", "value": phone, "type": "phone", "required": False})
    return fields


def _extract_key_value(raw_message: str, keys: tuple[str, ...]) -> str:
    all_keys = (
        "email",
        "mail",
        "password",
        "pass",
        "mat khau",
        "mật khẩu",
        "phone",
        "sdt",
        "so dien thoai",
        "số điện thoại",
        "username",
        "tai khoan",
        "tài khoản",
        "full name",
        "ho ten",
        "họ tên",
        "name",
        "ten",
        "tên",
    )
    key_pattern = "|".join(re.escape(item) for item in sorted(all_keys, key=len, reverse=True))
    matches = list(re.finditer(rf"(?<![A-Za-z0-9_-])(?:{key_pattern})(?![A-Za-z0-9_-])", raw_message, flags=re.IGNORECASE))
    wanted = {item.lower() for item in keys}
    for index, match in enumerate(matches):
        if match.group(0).lower() not in wanted:
            continue
        value_start = match.end()
        separator = re.match(r"\s*(?:=|:|la|là)?\s*", raw_message[value_start:], flags=re.IGNORECASE)
        if separator:
            value_start += separator.end()
        value_end = matches[index + 1].start() if index + 1 < len(matches) else len(raw_message)
        value = raw_message[value_start:value_end].strip().strip(",;").strip().strip('"').strip("'")
        value = re.sub(
            r"\s*\b(?:khong|không)\s+submit\b.*$",
            "",
            value,
            flags=re.IGNORECASE,
        ).strip().strip(",;.").strip().strip('"').strip("'")
        value = re.sub(
            r"\s*\b(?:chi|chỉ)\s+(?:chuan bi|chuẩn bị)\b.*$",
            "",
            value,
            flags=re.IGNORECASE,
        ).strip().strip(",;.").strip().strip('"').strip("'")
        value = re.sub(
            r"\s*\b(?:va|và)\s+(?:cho|chờ)\s+toi\s+(?:xac nhan|xác nhận)\b.*$",
            "",
            value,
            flags=re.IGNORECASE,
        ).strip().strip(",;.").strip().strip('"').strip("'")
        if value and value.lower() not in {"voi", "với", "with", "bang", "bằng"}:
            return value[:160]
    return ""


def _registration_window_hint(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url)
    return parsed.netloc.replace("www.", "") if parsed.netloc else ""


def _starts_with_any_prefix(normalized: str, prefixes: tuple[str, ...]) -> bool:
    return any(normalized.startswith(prefix.strip()) for prefix in prefixes)


def _resolve_focus_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    del settings
    if not _starts_with_any_prefix(normalized, FOCUS_PREFIXES):
        return DesktopActionPlan()
    window_title = _extract_focus_target(raw_message, normalized)
    if not window_title:
        return DesktopActionPlan()
    return DesktopActionPlan(
        matched=True,
        intent="focus_window",
        adapter_name="gui",
        action="activate_window",
        target=window_title,
        summary=f"Focus window {window_title}",
        detail="Resolved window focus request.",
        canonical_target=window_title,
        auto_execute=True,
        subject="window_focus",
    )


def _resolve_type_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    del settings
    payload = _extract_type_request(raw_message, normalized)
    if payload is None:
        return DesktopActionPlan()
    return DesktopActionPlan(
        matched=True,
        intent="type_window_text",
        adapter_name="gui",
        action="send_keys",
        target=str(payload.get("window_title") or ""),
        parameters={
            "window_title": str(payload.get("window_title") or ""),
            "keys": str(payload.get("text") or ""),
            "pause_ms": 350,
            "allow_active_window_fallback": False,
        },
        summary=f"Type text into {payload.get('window_title')}",
        detail="Resolved desktop typing request.",
        canonical_target=str(payload.get("window_title") or ""),
        auto_execute=False,
        subject="window_type",
    )


def _resolve_click_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    del settings
    payload = _extract_click_request(raw_message, normalized)
    if payload is None:
        return DesktopActionPlan()
    label = str(payload.get("label") or "")
    window_title_hint = str(payload.get("window_title_hint") or "")
    normalized_hint = _normalize(window_title_hint).strip(" .")
    if normalized_hint in {"trang nay", "current page", "current browser page"}:
        window_title_hint = ""
    summary_target = window_title_hint or "active browser window"
    auto_execute = normalized_hint in {"trang nay", "current page", "current browser page"}
    return DesktopActionPlan(
        matched=True,
        intent="click_window_label",
        adapter_name="browser_session",
        action="click_text",
        target=label,
        parameters={"window_title_hint": window_title_hint} if window_title_hint else {},
        summary=f"Click `{label}` in {summary_target}",
        detail="Resolved desktop click-text request.",
        canonical_target=label,
        auto_execute=auto_execute,
        subject="window_click",
    )


def _resolve_browser_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    direct_url = _extract_url(raw_message)
    if direct_url:
        return DesktopActionPlan(
            matched=True,
            intent="open_browser_url",
            adapter_name="web_browser",
            action="open_url",
            target=direct_url,
            summary=f"Open URL: {direct_url}",
            detail="Resolved direct URL open request.",
            canonical_target=direct_url,
            auto_execute=True,
            subject="browser_url",
        )

    destination = NavigationMemory(settings=settings).resolve_open_target(normalized)
    if destination is not None:
        return _build_browser_destination_plan(
            target=destination.target,
            subject=destination.id or destination.title or "browser_destination",
            summary_label=destination.title or destination.id or destination.target,
            detail=f"Resolved navigation destination `{destination.id or destination.title}`.",
        )

    soft_alias = _resolve_soft_preferred_site_alias(normalized)
    if soft_alias is not None:
        default_url = SITE_ALIASES[soft_alias]
        preferred_target, preference_detail = _resolve_preferred_site_target(
            alias=soft_alias,
            default_url=default_url,
            settings=settings,
        )
        return _build_browser_destination_plan(
            target=preferred_target,
            subject=soft_alias,
            summary_label=soft_alias,
            detail=f"{preference_detail} Resolved natural preferred-site phrase.",
        )

    for alias, url in sorted(SITE_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            preferred_target, preference_detail = _resolve_preferred_site_target(
                alias=alias,
                default_url=url,
                settings=settings,
            )
            return _build_browser_destination_plan(
                target=preferred_target,
                subject=alias,
                summary_label=alias,
                detail=preference_detail,
            )

    generic_target = _resolve_generic_browser_target(raw_message, normalized, settings=settings)
    if generic_target is not None:
        return _build_browser_destination_plan(
            target=generic_target["target"],
            subject=generic_target["subject"],
            summary_label=generic_target["summary_label"],
            detail=generic_target["detail"],
        )

    return DesktopActionPlan()


def _resolve_browser_observe_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    del settings
    if not _looks_like_browser_observe_request(normalized):
        return DesktopActionPlan()
    target_url = _extract_url(raw_message) or ""
    window_title_hint = _extract_browser_title_hint(raw_message, normalized)
    target_label = target_url or window_title_hint or "current browser page"
    return DesktopActionPlan(
        matched=True,
        intent="observe_browser_page",
        adapter_name="browser_session",
        action="observe_page",
        target=target_url or None,
        parameters={
            "window_title_hint": window_title_hint,
            "goal": "Describe the visible browser page and extract the important visible content.",
        },
        summary=f"Observe browser page: {target_label}",
        detail="Resolved browser observation request.",
        canonical_target=target_label,
        auto_execute=True,
        subject="browser_observe",
    )


def _extract_browser_title_hint(raw_message: str, normalized: str) -> str:
    quoted = _extract_quoted_values(raw_message)
    if quoted:
        return quoted[-1]
    for marker in (" in ", " on ", " trong ", " tren "):
        index = normalized.rfind(marker)
        if index < 0:
            continue
        suffix = raw_message[index + len(marker) :].strip(" \"'")
        if suffix and "://" not in suffix:
            return suffix[:120]
    return ""


def _build_browser_destination_plan(
    *,
    target: str,
    subject: str,
    summary_label: str,
    detail: str,
) -> DesktopActionPlan:
    return DesktopActionPlan(
        matched=True,
        intent="open_browser_url",
        adapter_name="web_browser",
        action="open_url",
        target=target,
        summary=f"Open {summary_label}: {target}",
        detail=detail,
        canonical_target=target,
        auto_execute=True,
        subject=subject,
    )


def _resolve_generic_browser_target(raw_message: str, normalized: str, *, settings) -> dict[str, str] | None:
    subject_phrase = _extract_open_target_phrase(raw_message, normalized)
    if not subject_phrase:
        return None
    normalized_subject = _normalize(subject_phrase)
    if not normalized_subject:
        return None
    if _resolve_folder_alias(normalized_subject, settings=settings) is not None:
        return None
    if _match_ide_kind(normalized_subject) is not None:
        return None
    if any(hint in normalized_subject for hint in LOCAL_OPEN_HINTS):
        return None

    inferred_url = _infer_http_url_from_phrase(subject_phrase)
    if inferred_url:
        return {
            "target": inferred_url,
            "subject": _slug_subject(normalized_subject),
            "summary_label": subject_phrase,
            "detail": "Resolved unfamiliar browser target from inferred domain.",
        }

    if not _looks_like_generic_web_target(normalized_subject):
        return None

    return {
        "target": _build_live_search_url(subject_phrase),
        "subject": _slug_subject(normalized_subject),
        "summary_label": subject_phrase,
        "detail": "Resolved unfamiliar browser target via web search fallback.",
    }


def _resolve_preferred_site_target(*, alias: str, default_url: str, settings) -> tuple[str, str]:
    recent_target = _preferred_site_from_browser_state(default_url=default_url, settings=settings)
    if recent_target:
        return recent_target, f"Resolved site alias `{alias}` via active browser session/profile."
    preference_target = _preferred_site_from_preferences(alias=alias, default_url=default_url, settings=settings)
    if preference_target:
        return preference_target, f"Resolved site alias `{alias}` via user preferred_sites."
    return default_url, f"Resolved site alias `{alias}`."


def _preferred_site_from_preferences(*, alias: str, default_url: str, settings) -> str:
    path = Path(settings.external_brain_dir) / "user" / "preferences" / "preferences.json"
    payload = _read_json_file(path)
    preferred_sites = payload.get("preferred_sites")
    if not isinstance(preferred_sites, dict):
        return ""
    alias_keys = {alias.strip().lower()}
    host = _host_for_url(default_url)
    if host:
        alias_keys.add(host)
        alias_keys.add(host.removeprefix("www."))
    for key in alias_keys:
        value = preferred_sites.get(key)
        if isinstance(value, str) and _url_matches_site_family(value, default_url):
            return value.strip()
    return ""


def _preferred_site_from_browser_state(*, default_url: str, settings) -> str:
    candidates = [
        str((_read_json_file(Path(settings.state_dir) / "browser_extension" / "session.json")).get("url") or "").strip(),
        str((_read_json_file(Path(settings.state_dir) / "browser_debug" / "status.json")).get("last_page_url") or "").strip(),
    ]
    for candidate in candidates:
        if _url_matches_site_family(candidate, default_url):
            return candidate
    return ""


def _url_matches_site_family(candidate_url: str, default_url: str) -> bool:
    candidate_host = _host_for_url(candidate_url)
    default_host = _host_for_url(default_url)
    if not candidate_host or not default_host:
        return False
    return (
        candidate_host == default_host
        or candidate_host.endswith(f".{default_host}")
        or default_host.endswith(f".{candidate_host}")
    )


def _host_for_url(value: str) -> str:
    parsed = urlparse(str(value or "").strip())
    return str(parsed.netloc or "").strip().lower().removeprefix("www.")


def _read_json_file(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return json.loads(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
        except (OSError, json.JSONDecodeError):
            return {}
    return {}


def _resolve_soft_preferred_site_alias(normalized: str) -> str | None:
    compact = _normalize(normalized)
    for alias, phrases in SOFT_PREFERRED_SITE_PHRASES.items():
        for phrase in phrases:
            if phrase in compact:
                return alias
    return None


def _extract_open_target_phrase(raw_message: str, normalized: str) -> str:
    quoted = _extract_quoted_values(raw_message)
    if quoted and _looks_like_open_request(normalized):
        return quoted[-1]
    cleaned = re.sub(
        r"^(?:jarvis,\s*|javis,\s*)?(?:mo|mở|open|launch|start|vao|vào|bat|bật|chay|chạy)\s+",
        "",
        str(raw_message or "").strip(),
        flags=re.IGNORECASE,
    ).strip()
    cleaned = re.sub(
        r"\s+(?:giup toi|giúp tôi|dum toi|dùm tôi|cho toi|cho tôi|nhe|nhé|di|đi|len|lên)\s*$",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip(" \"'`.,;:!?")
    return cleaned[:160]


def _infer_http_url_from_phrase(phrase: str) -> str:
    candidate = str(phrase or "").strip().strip(" \"'`").rstrip(".,;:!?")
    if not candidate:
        return ""
    compact = candidate.replace(" ", "")
    if compact.startswith(("http://", "https://")):
        return compact
    if re.fullmatch(r"(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s]*)?", compact, flags=re.IGNORECASE):
        return compact if compact.startswith(("http://", "https://")) else f"https://{compact}"
    return ""


def _looks_like_generic_web_target(normalized_subject: str) -> bool:
    if not normalized_subject:
        return False
    if any(hint in normalized_subject for hint in GENERIC_WEB_HINTS):
        return True
    tokens = [token for token in normalized_subject.split() if token]
    return len(tokens) >= 2


def _slug_subject(normalized_subject: str) -> str:
    parts = [part for part in re.split(r"[^a-z0-9]+", normalized_subject) if part]
    return "_".join(parts[:6]) or "browser_destination"


def _resolve_browser_launch(url: str) -> tuple[str | None, list[str]]:
    for _browser_name, candidates, args_builder in WINDOWS_BROWSER_CANDIDATES:
        for candidate in candidates:
            if candidate.exists():
                return str(candidate), args_builder(url)
    return None, []


def _resolve_ide_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    ide_kind = _match_ide_kind(normalized)
    if ide_kind is None:
        return DesktopActionPlan()

    workspace = _resolve_workspace_target(raw_message, normalized, settings=settings)
    executable = _resolve_ide_executable(ide_kind)
    if executable is None:
        label = "IDE" if ide_kind == "generic_ide" else ide_kind.replace("_", " ")
        return DesktopActionPlan(
            matched=True,
            intent="open_ide_workspace",
            summary=f"Open {label} for workspace {workspace}",
            detail=f"Detected {label} request but no supported executable is available on this machine.",
            canonical_target=str(workspace),
            blocked_reason=f"No supported executable found for {label}.",
            subject="ide",
        )

    return DesktopActionPlan(
        matched=True,
        intent="open_ide_workspace",
        adapter_name="gui",
        action="launch_process",
        target=str(executable),
        parameters={"args": [str(workspace)]},
        summary=f"Open IDE `{Path(executable).name}` for workspace {workspace}",
        detail="Resolved IDE open request.",
        canonical_target=str(workspace),
        auto_execute=True,
        subject="ide",
    )


def _resolve_folder_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    folder_path = _extract_explicit_path(raw_message, settings=settings)
    if folder_path is None:
        folder_path = _resolve_folder_alias(normalized, settings=settings)
    elif folder_path.exists() and folder_path.is_file():
        return DesktopActionPlan()
    elif not folder_path.exists() and folder_path.suffix:
        return DesktopActionPlan()

    if folder_path is None:
        return DesktopActionPlan()

    if not folder_path.exists() or not folder_path.is_dir():
        return DesktopActionPlan(
            matched=True,
            intent="open_local_folder",
            summary=f"Open folder {folder_path}",
            detail=f"Detected folder open request but the target path does not exist: {folder_path}",
            canonical_target=str(folder_path),
            blocked_reason=f"Folder does not exist: {folder_path}",
            subject="folder",
        )

    return DesktopActionPlan(
        matched=True,
        intent="open_local_folder",
        adapter_name="gui",
        action="launch_process",
        target="explorer.exe",
        parameters={"args": [str(folder_path)]},
        summary=f"Open folder {folder_path}",
        detail="Resolved local folder open request.",
        canonical_target=str(folder_path),
        auto_execute=True,
        subject="folder",
    )


def _resolve_file_action(raw_message: str, normalized: str, *, settings) -> DesktopActionPlan:
    file_path = _extract_explicit_path(raw_message, settings=settings)
    if file_path is None:
        return DesktopActionPlan()
    if file_path.exists() and file_path.is_dir():
        return DesktopActionPlan()
    if not file_path.exists():
        return DesktopActionPlan(
            matched=True,
            intent="open_local_file",
            summary=f"Open file {file_path}",
            detail=f"Detected file open request but the target path does not exist: {file_path}",
            canonical_target=str(file_path),
            blocked_reason=f"File does not exist: {file_path}",
            subject="file",
        )
    return DesktopActionPlan(
        matched=True,
        intent="open_local_file",
        adapter_name="gui",
        action="open_path",
        target=str(file_path),
        parameters={"path": str(file_path)},
        summary=f"Open file {file_path}",
        detail="Resolved local file open request.",
        canonical_target=str(file_path),
        auto_execute=True,
        subject="file",
    )


def _extract_url(text: str) -> str | None:
    match = re.search(r"(?:https?|file)://[^\s]+", text, flags=re.IGNORECASE)
    if not match:
        return None
    url = match.group(0).rstrip(").,;!?")
    parsed = urlparse(url)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        return url
    if parsed.scheme == "file" and (parsed.netloc or parsed.path):
        return url
    return None


def _extract_quoted_values(text: str) -> list[str]:
    return [str(item or "").strip() for item in re.findall(r'["\']([^"\']+)["\']', str(text or "")) if str(item or "").strip()]


def _extract_focus_target(raw_message: str, normalized: str) -> str:
    quoted = _extract_quoted_values(raw_message)
    if quoted:
        return quoted[-1]
    for prefix in FOCUS_PREFIXES:
        if normalized.startswith(prefix):
            return raw_message[len(prefix) :].strip(" \"'")
    return ""


def _extract_type_request(raw_message: str, normalized: str) -> dict[str, str] | None:
    quoted = _extract_quoted_values(raw_message)
    if len(quoted) >= 2:
        if _starts_with_any_prefix(normalized, TYPE_PREFIXES):
            return {"text": quoted[0], "window_title": quoted[1]}
    match = re.search(
        r'^(?:type|type text|nhap|go)\s+["\'](?P<text>[^"\']+)["\']\s+(?:into|vao|to)\s+["\'](?P<window>[^"\']+)["\']\s*$',
        str(raw_message or "").strip(),
        flags=re.IGNORECASE,
    )
    if match is None:
        return None
    return {
        "text": str(match.group("text") or "").strip(),
        "window_title": str(match.group("window") or "").strip(),
    }


def _extract_click_request(raw_message: str, normalized: str) -> dict[str, str] | None:
    quoted = _extract_quoted_values(raw_message)
    if quoted and _starts_with_any_prefix(normalized, CLICK_PREFIXES):
        payload = {"label": quoted[0], "window_title_hint": quoted[1] if len(quoted) > 1 else ""}
        if payload["label"]:
            return payload
    natural = re.search(
        r"^(?:jarvis,\s*)?(?:click|bam|nhan)\s+(?:nut\s+)?(?P<label>.+?)(?:\s+(?:in|on|trong|tren)\s+(?P<window>.+))?\s*$",
        str(raw_message or "").strip(),
        flags=re.IGNORECASE,
    )
    if natural is not None:
        label = str(natural.group("label") or "").strip(" \"'`.,;:!?")
        if label:
            return {
                "label": label,
                "window_title_hint": str(natural.group("window") or "").strip(" \"'`"),
            }
    match = re.search(
        r'^(?:click|click text|bam|nhan)\s+["\'](?P<label>[^"\']+)["\'](?:\s+(?:in|on|trong|tren)\s+["\'](?P<window>[^"\']+)["\'])?\s*$',
        str(raw_message or "").strip(),
        flags=re.IGNORECASE,
    )
    if match is None:
        return None
    return {
        "label": str(match.group("label") or "").strip(),
        "window_title_hint": str(match.group("window") or "").strip(),
    }


def _extract_explicit_path(text: str, *, settings=None) -> Path | None:
    quoted = re.findall(r'["\']([^"\']+)["\']', text)
    if quoted:
        for item in quoted:
            resolved = _resolve_path_reference(item, settings=settings)
            if resolved is not None:
                return resolved
    match = re.search(r"([A-Za-z]:[\\/][^\r\n]+)", text)
    if not match:
        return None
    raw = match.group(1).strip().rstrip(".,;!?")
    resolved = _resolve_path_reference(raw, settings=settings)
    return resolved if resolved is not None else Path(raw).expanduser()


def _resolve_path_reference(raw: str, *, settings=None) -> Path | None:
    candidate = str(raw or "").strip().rstrip(".,;!?")
    if not candidate or "://" in candidate:
        return None
    path = Path(candidate).expanduser()
    if path.is_absolute():
        return path
    if settings is None:
        return None
    workspace_path = (settings.root_dir / path).resolve()
    if workspace_path.exists():
        return workspace_path
    if path.suffix or any(separator in candidate for separator in ("\\", "/")):
        return workspace_path
    return None


def _resolve_workspace_target(raw_message: str, normalized: str, *, settings) -> Path:
    explicit = _extract_explicit_path(raw_message, settings=settings)
    if explicit is not None:
        return explicit
    folder_alias = _resolve_folder_alias(normalized, settings=settings)
    if folder_alias is not None:
        return folder_alias
    return settings.root_dir


def _resolve_folder_alias(normalized: str, *, settings) -> Path | None:
    padded = f" {normalized} "
    if any(token in padded for token in (" repo nay ", " workspace ", " project nay ", " du an nay ", " repo hien tai ")):
        return settings.root_dir
    home = Path.home()
    for alias, folder_name in SPECIAL_FOLDER_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            return home / folder_name
    if any(token in padded for token in (" thu muc hien tai ", " folder hien tai ", " thu muc repo ", " folder repo ")):
        return settings.root_dir
    return None


def _match_ide_kind(normalized: str) -> str | None:
    for ide_kind, keywords in IDE_KEYWORDS.items():
        for keyword in keywords:
            if re.search(rf"\b{re.escape(keyword)}\b", normalized):
                return ide_kind
    return None


def _resolve_ide_executable(ide_kind: str) -> str | None:
    candidates = _ide_candidate_paths(ide_kind)
    for candidate in candidates:
        if candidate is None:
            continue
        if isinstance(candidate, Path):
            if candidate.exists():
                return str(candidate)
            continue
        located = shutil.which(candidate)
        if located:
            return located
        if ide_kind in {"vscode", "cursor"}:
            return candidate
    if ide_kind == "generic_ide":
        for fallback_kind in ("cursor", "vscode", "pycharm", "visual_studio"):
            resolved = _resolve_ide_executable(fallback_kind)
            if resolved:
                return resolved
    return None


def _ide_candidate_paths(ide_kind: str) -> list[str | Path | None]:
    local_appdata = Path(os.getenv("LOCALAPPDATA", ""))
    program_files = Path(os.getenv("ProgramFiles", ""))
    program_files_x86 = Path(os.getenv("ProgramFiles(x86)", ""))

    candidates: dict[str, list[str | Path | None]] = {
        "vscode": [
            shutil.which("code"),
            shutil.which("code.cmd"),
            local_appdata / "Programs" / "Microsoft VS Code" / "Code.exe",
        ],
        "cursor": [
            shutil.which("cursor"),
            shutil.which("cursor.cmd"),
            local_appdata / "Programs" / "Cursor" / "Cursor.exe",
        ],
        "pycharm": [
            shutil.which("pycharm64.exe"),
            local_appdata / "Programs" / "PyCharm Community" / "bin" / "pycharm64.exe",
            local_appdata / "Programs" / "PyCharm Professional" / "bin" / "pycharm64.exe",
        ],
        "visual_studio": [
            shutil.which("devenv.exe"),
            program_files / "Microsoft Visual Studio" / "2022" / "Community" / "Common7" / "IDE" / "devenv.exe",
            program_files / "Microsoft Visual Studio" / "2022" / "Professional" / "Common7" / "IDE" / "devenv.exe",
            program_files_x86 / "Microsoft Visual Studio" / "2022" / "Community" / "Common7" / "IDE" / "devenv.exe",
        ],
        "generic_ide": [],
    }
    return candidates.get(ide_kind, [])
