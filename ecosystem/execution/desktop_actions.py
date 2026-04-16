from __future__ import annotations

import os
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ecosystem.config import get_settings
from ecosystem.memory.navigation import NavigationMemory


OPEN_VERBS = (
    "mo ",
    "mo\t",
    "mo\n",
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
    if not _looks_like_desktop_request(normalized):
        return DesktopActionPlan()

    settings = settings or get_settings()

    focus_plan = _resolve_focus_action(raw_message, normalized, settings=settings)
    if focus_plan.matched:
        return focus_plan

    type_plan = _resolve_type_action(raw_message, normalized, settings=settings)
    if type_plan.matched:
        return type_plan

    click_plan = _resolve_click_action(raw_message, normalized, settings=settings)
    if click_plan.matched:
        return click_plan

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
    padded = f" {normalized} "
    if any(verb in padded for verb in OPEN_VERBS):
        return True
    return normalized.startswith("mo") or normalized.startswith("open ")


def _looks_like_desktop_request(normalized: str) -> bool:
    if _looks_like_open_request(normalized):
        return True
    if _starts_with_any_prefix(normalized, FOCUS_PREFIXES):
        return True
    if _starts_with_any_prefix(normalized, TYPE_PREFIXES):
        return True
    if _starts_with_any_prefix(normalized, CLICK_PREFIXES):
        return True
    return False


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
    summary_target = window_title_hint or "active browser window"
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
        auto_execute=False,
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

    for alias, url in SITE_ALIASES.items():
        if re.search(rf"\b{re.escape(alias)}\b", normalized):
            return _build_browser_destination_plan(
                target=url,
                subject=alias,
                summary_label=alias,
                detail=f"Resolved site alias `{alias}`.",
            )

    return DesktopActionPlan()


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
    match = re.search(r"https?://[^\s]+", text, flags=re.IGNORECASE)
    if not match:
        return None
    url = match.group(0).rstrip(").,;!?")
    parsed = urlparse(url)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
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
