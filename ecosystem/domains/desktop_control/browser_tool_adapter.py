"""Simple web browser tool adapter (fetch / open_url) — G5 split from ``software_tools``."""

from __future__ import annotations

import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings

from .browser_debug import BrowserDebugBridge
from .browser_extension import BrowserExtensionBridge
from .software_tool_constants import BROWSER_ACTIONS
from .software_tool_models import ToolActionRequest, ToolAdapterRuntime

_DEFAULT_FETCH_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
}


class BrowserToolAdapter(ToolAdapterRuntime):
    def __init__(
        self,
        *,
        extension_bridge: BrowserExtensionBridge | None = None,
        debug_bridge: BrowserDebugBridge | None = None,
    ) -> None:
        settings = get_settings()
        self.extension_bridge = extension_bridge or BrowserExtensionBridge(
            state_dir=settings.state_dir,
            root_dir=settings.root_dir,
        )
        self.debug_bridge = debug_bridge or BrowserDebugBridge(
            state_dir=settings.state_dir,
            root_dir=settings.root_dir,
        )

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in BROWSER_ACTIONS:
            raise ValueError(f"Unsupported browser action: {action}")
        target = str(request.target or "").strip()
        if not target:
            raise ValueError("Browser target is required")
        normalized = self._normalize_target(target)
        return {
            "adapter_name": "web_browser",
            "action": action,
            "target": target,
            "normalized_target": normalized["normalized_target"],
            "target_kind": normalized["target_kind"],
            "resolved_path": normalized.get("resolved_path"),
        }

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = self.preview(request)
        action = preview["action"]
        timeout_seconds = max(1, int(request.timeout_seconds or 30))
        if action == "fetch":
            return self._fetch(preview, timeout_seconds=timeout_seconds)
        if action == "open_url":
            open_result = self._open_url(str(preview["normalized_target"]))
            evidence = {
                "opened": bool(open_result["opened"]),
                "url": preview["normalized_target"],
                "launcher": open_result["launcher"],
            }
            evidence.update(dict(open_result.get("evidence") or {}))
            if open_result.get("pid") is not None:
                evidence["pid"] = open_result["pid"]
            if open_result.get("command") is not None:
                evidence["command"] = open_result["command"]
            return {
                "status": "completed",
                "detail": f"Browser open request issued via {open_result['launcher']}.",
                "evidence": evidence,
            }
        raise ValueError(f"Unsupported browser action: {action}")

    def _open_url(self, target: str) -> dict[str, Any]:
        extension_result = self.extension_bridge.open_url(target, timeout_seconds=20)
        if extension_result is not None:
            evidence = dict(extension_result.get("evidence") or {})
            return {
                "opened": True,
                "launcher": "browser_extension",
                "pid": extension_result.get("pid") or evidence.get("pid"),
                "command": extension_result.get("command") or [],
                "evidence": evidence,
            }
        browser_process = self._try_launch_windows_browser(target)
        if browser_process is not None:
            return browser_process
        if os.name == "nt" and hasattr(os, "startfile"):
            try:
                os.startfile(target)  # type: ignore[attr-defined]
                return {"opened": True, "launcher": "windows_shell"}
            except OSError:
                pass
        opened = webbrowser.open(target, new=1, autoraise=True)
        if opened:
            return {"opened": True, "launcher": "webbrowser"}
        debug_result = self.debug_bridge.open_url(target, timeout_seconds=20)
        if debug_result is not None:
            evidence = dict(debug_result.get("evidence") or {})
            return {
                "opened": True,
                "launcher": "browser_debug",
                "pid": debug_result.get("pid") or evidence.get("pid"),
                "command": debug_result.get("command") or [],
                "evidence": evidence,
            }
        return {"opened": False, "launcher": "webbrowser"}

    def _try_launch_windows_browser(self, target: str) -> dict[str, Any] | None:
        if os.name != "nt":
            return None
        for executable, args in self._windows_browser_candidates(target):
            if not Path(executable).exists():
                continue
            process = subprocess.Popen([executable, *args], cwd=str(get_settings().root_dir))
            return {
                "opened": True,
                "launcher": "browser_process",
                "pid": process.pid,
                "command": [executable, *args],
            }
        return None

    def _windows_browser_candidates(self, target: str) -> list[tuple[str, list[str]]]:
        local_appdata = Path(os.getenv("LOCALAPPDATA", ""))
        program_files = Path(os.getenv("ProgramFiles", ""))
        program_files_x86 = Path(os.getenv("ProgramFiles(x86)", ""))
        return [
            (str(program_files / "CocCoc" / "Browser" / "Application" / "browser.exe"), ["--new-window", target]),
            (str(local_appdata / "CocCoc" / "Browser" / "Application" / "browser.exe"), ["--new-window", target]),
            (str(program_files_x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe"), ["--new-window", target]),
            (str(program_files / "Microsoft" / "Edge" / "Application" / "msedge.exe"), ["--new-window", target]),
            (str(local_appdata / "Google" / "Chrome" / "Application" / "chrome.exe"), ["--new-window", target]),
            (str(program_files / "Google" / "Chrome" / "Application" / "chrome.exe"), ["--new-window", target]),
            (str(program_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe"), ["--new-window", target]),
            (str(program_files / "Mozilla Firefox" / "firefox.exe"), ["-new-window", target]),
            (str(local_appdata / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"), ["--new-window", target]),
            (str(program_files / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe"), ["--new-window", target]),
        ]

    def _fetch(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        normalized_target = str(preview["normalized_target"])
        target_kind = str(preview["target_kind"])
        if target_kind == "file":
            path = Path(str(preview["resolved_path"]))
            text = path.read_text(encoding="utf-8", errors="replace")
            source = path.as_uri()
        else:
            try:
                req = urllib.request.Request(
                    normalized_target,
                    headers=dict(_DEFAULT_FETCH_HEADERS),
                    method="GET",
                )
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(req, timeout=timeout_seconds) as response:
                    text = response.read(200000).decode("utf-8", errors="replace")
            except urllib.error.URLError as exc:
                raise RuntimeError(f"Browser fetch failed: {exc.reason}") from exc
            source = normalized_target
        title = self._extract_title(text)
        snippet = self._extract_snippet(text)
        content_text = self._extract_plain_text(text, limit=12000)
        return {
            "status": "completed",
            "detail": "Browser fetch completed.",
            "evidence": {
                "source": source,
                "title": title,
                "snippet": snippet,
                "content_text": content_text,
                "content_length": len(text),
            },
        }

    def _normalize_target(self, target: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(target)
        if parsed.scheme in {"http", "https", "file"}:
            if parsed.scheme == "file":
                path = Path(urllib.request.url2pathname(parsed.path))
                return {
                    "normalized_target": target,
                    "target_kind": "file",
                    "resolved_path": str(path),
                }
            return {"normalized_target": target, "target_kind": "url"}
        path = Path(target).expanduser()
        if path.exists():
            return {
                "normalized_target": path.resolve().as_uri(),
                "target_kind": "file",
                "resolved_path": str(path.resolve()),
            }
        raise ValueError(f"Browser target is not a valid URL or existing file: {target}")

    def _extract_title(self, text: str) -> str | None:
        match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            return None
        return re.sub(r"\s+", " ", match.group(1)).strip() or None

    def _extract_snippet(self, text: str, *, limit: int = 200) -> str:
        plain = self._extract_plain_text(text, limit=max(limit, 200))
        return plain[:limit]

    def _extract_plain_text(self, text: str, *, limit: int = 12000) -> str:
        without_scripts = re.sub(r"<script.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
        without_styles = re.sub(r"<style.*?</style>", " ", without_scripts, flags=re.IGNORECASE | re.DOTALL)
        plain = re.sub(r"<[^>]+>", " ", without_styles)
        collapsed = re.sub(r"\s+", " ", plain).strip()
        return collapsed[:limit]
