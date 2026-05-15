from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from websockets.sync.client import connect


DEBUG_BROWSER_CANDIDATES = (
    (
        "coccoc",
        (
            Path(os.getenv("ProgramFiles", "")) / "CocCoc" / "Browser" / "Application" / "browser.exe",
            Path(os.getenv("LOCALAPPDATA", "")) / "CocCoc" / "Browser" / "Application" / "browser.exe",
            Path(os.getenv("ProgramFiles(x86)", "")) / "CocCoc" / "Browser" / "Application" / "browser.exe",
        ),
    ),
    (
        "chrome",
        (
            Path(os.getenv("LOCALAPPDATA", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.getenv("ProgramFiles", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
            Path(os.getenv("ProgramFiles(x86)", "")) / "Google" / "Chrome" / "Application" / "chrome.exe",
        ),
    ),
    (
        "msedge",
        (
            Path(os.getenv("ProgramFiles(x86)", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            Path(os.getenv("ProgramFiles", "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ),
    ),
    (
        "brave",
        (
            Path(os.getenv("LOCALAPPDATA", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
            Path(os.getenv("ProgramFiles", "")) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
        ),
    ),
)

UI_LABEL_VARIANTS = {
    "tao tai khoan moi": ("create new account", "sign up"),
    "dang nhap": ("log in", "login", "sign in"),
    "email": ("email address", "email address or mobile number", "email or phone number"),
    "mat khau": ("password",),
    "quen mat khau": ("forgot password", "forgotten password"),
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BrowserDebugBridge:
    def __init__(self, *, state_dir: Path, root_dir: Path) -> None:
        self.state_dir = state_dir
        self.root_dir = root_dir
        self.runtime_dir = self.state_dir / "browser_debug"
        self.profile_dir = self.runtime_dir / "profile"
        self.status_path = self.runtime_dir / "status.json"
        self.ports = (9222, 9223)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

    def open_url(self, target_url: str, *, timeout_seconds: int) -> dict[str, Any] | None:
        session = self.ensure_session(initial_url=target_url, timeout_seconds=timeout_seconds)
        if session is None:
            return None
        target_info = self._ensure_page_target(
            target_url=target_url,
            title_hint="",
            timeout_seconds=timeout_seconds,
        )
        evidence = {
            "url": target_url,
            "launcher": "browser_debug",
            "browser": str(session.get("browser_name") or ""),
            "port": int(session.get("port") or 0),
        }
        if int(session.get("pid") or 0) > 0:
            evidence["pid"] = int(session["pid"])
        if target_info is not None:
            evidence["target_id"] = str(target_info.get("id") or "")
            evidence["title"] = str(target_info.get("title") or "")
            evidence["web_socket_debugger_url"] = str(target_info.get("webSocketDebuggerUrl") or "")
            self._remember_page(
                {
                    "title": str(target_info.get("title") or ""),
                    "url": str(target_info.get("url") or target_url),
                },
                session=session,
            )
        return {
            "opened": True,
            "launcher": "browser_debug",
            "pid": evidence.get("pid"),
            "command": session.get("command") or [],
            "evidence": evidence,
        }

    def snapshot(self) -> dict[str, Any]:
        payload = self._read_status()
        if not payload:
            return {
                "updated_at": None,
                "status": "missing",
                "available": False,
                "detail": "Browser debug status has not been written yet.",
                "path": str(self.status_path),
            }
        status = str(payload.get("status") or "").strip().lower()
        available = status == "running"
        payload["available"] = available
        payload["detail"] = str(payload.get("detail") or ("Browser debug session is active." if available else "Browser debug session is not active."))
        payload["path"] = str(self.status_path)
        return payload

    def observe_page(
        self,
        *,
        target_url: str,
        title_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        target = self._ensure_page_target(
            target_url=target_url,
            title_hint=title_hint,
            timeout_seconds=timeout_seconds,
        )
        if target is None:
            return None
        snapshot = self._snapshot_target(target, timeout_seconds=timeout_seconds)
        if snapshot is None:
            return None
        self._remember_page(snapshot)
        evidence = self._observation_evidence(snapshot, target=target_url, lane="browser_cdp")
        return {
            "status": "completed",
            "detail": "Browser CDP observation completed.",
            "evidence": evidence,
        }

    def click_text(
        self,
        *,
        label: str,
        target_url: str,
        title_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        target = self._ensure_page_target(
            target_url=target_url,
            title_hint=title_hint,
            timeout_seconds=timeout_seconds,
        )
        if target is None:
            return None
        before = self._snapshot_target(target, timeout_seconds=timeout_seconds)
        if before is None:
            return None
        result = self._evaluate_target(
            str(target.get("webSocketDebuggerUrl") or ""),
            self._click_expression(self._label_variants(label)),
            timeout_seconds=timeout_seconds,
        )
        if result is None:
            return None
        clicked = bool(result.get("clicked"))
        if not clicked:
            return {
                "status": "blocked",
                "detail": (
                    f"Refused to act on `{label}` because multiple visible targets still match."
                    if str(result.get("reason") or "").strip() == "ambiguous"
                    else f"Could not locate a clickable target for `{label}`."
                ),
                "evidence": {
                    "label": label,
                    "navigation": {"url": target_url},
                    "reason": str(result.get("reason") or "not_found"),
                    "alternatives": list(result.get("alternatives") or []),
                    "via": "browser_cdp",
                    **({"safety_event": "ambiguous_target"} if str(result.get("reason") or "").strip() == "ambiguous" else {}),
                },
                "failure_category": "verification_failed",
            }
        time.sleep(0.6)
        after = self._snapshot_target(target, timeout_seconds=timeout_seconds)
        post_action = self._build_post_action(before, after)
        if after is not None:
            self._remember_page(after)
        return {
            "status": "completed",
            "detail": "Browser CDP click completed.",
            "evidence": {
                "label": label,
                "navigation": {"url": target_url},
                "window_title": str((after or before or {}).get("title") or ""),
                "tag": str(result.get("tag") or ""),
                "matched_text": str(result.get("text") or ""),
                "post_action": post_action,
                "via": "browser_cdp",
                "model": "browser_cdp",
            },
        }

    def fill_field(
        self,
        *,
        label: str,
        value: str,
        target_url: str,
        title_hint: str,
        submit: bool,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        target = self._ensure_page_target(
            target_url=target_url,
            title_hint=title_hint,
            timeout_seconds=timeout_seconds,
        )
        if target is None:
            return None
        before = self._snapshot_target(target, timeout_seconds=timeout_seconds)
        if before is None:
            return None
        result = self._evaluate_target(
            str(target.get("webSocketDebuggerUrl") or ""),
            self._fill_expression(self._label_variants(label), value, submit=submit),
            timeout_seconds=timeout_seconds,
        )
        if result is None:
            return None
        filled = bool(result.get("filled"))
        if not filled:
            reason = str(result.get("reason") or "not_found")
            safety_event = "ambiguous_target" if reason == "ambiguous" else "target_not_visible"
            return {
                "status": "blocked",
                "detail": (
                    f"Refused to fill `{label}` because multiple DOM fields matched."
                    if reason == "ambiguous"
                    else f"Could not locate a fillable target for `{label}`."
                ),
                "evidence": {
                    "label": label,
                    "value": value,
                    "navigation": {"url": target_url},
                    "reason": reason,
                    "safety_event": safety_event,
                    "alternatives": list(result.get("alternatives") or []),
                    "via": "browser_cdp",
                },
                "failure_category": "verification_failed",
            }
        time.sleep(0.6)
        after = self._snapshot_target(target, timeout_seconds=timeout_seconds)
        post_action = self._build_post_action(before, after)
        if after is not None:
            self._remember_page(after)
        return {
            "status": "completed",
            "detail": "Browser CDP fill completed.",
            "evidence": {
                "label": label,
                "value": value,
                "submitted": submit,
                "cleared_first": True,
                "navigation": {"url": target_url},
                "window_title": str((after or before or {}).get("title") or ""),
                "tag": str(result.get("tag") or ""),
                "field_type": str(result.get("type") or ""),
                "post_action": post_action,
                "via": "browser_cdp",
                "model": "browser_cdp",
            },
        }

    def ensure_session(self, *, initial_url: str, timeout_seconds: int) -> dict[str, Any] | None:
        running = self._detect_running_session()
        if running is not None:
            return running
        browser_name, executable = self._find_browser_executable()
        if not executable:
            self._write_status(
                {
                    "updated_at": _utc_now(),
                    "status": "missing_browser",
                    "detail": "No supported Chromium browser executable was found for CDP automation.",
                }
            )
            return None
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        for port in self.ports:
            command = [
                executable,
                f"--remote-debugging-port={port}",
                f"--user-data-dir={self.profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "--new-window",
                initial_url or "about:blank",
            ]
            process = subprocess.Popen(command, cwd=str(self.root_dir))
            started = self._wait_for_debug_endpoint(port=port, timeout_seconds=timeout_seconds)
            if started is not None:
                session = {
                    "updated_at": _utc_now(),
                    "status": "running",
                    "browser_name": browser_name,
                    "executable": executable,
                    "pid": process.pid,
                    "port": port,
                    "browser_version": str(started.get("Browser") or ""),
                    "web_socket_debugger_url": str(started.get("webSocketDebuggerUrl") or ""),
                    "command": command,
                }
                self._write_status(session)
                return session
        self._write_status(
            {
                "updated_at": _utc_now(),
                "status": "unreachable",
                "detail": "Browser debug endpoint did not become reachable after launch.",
                "browser_name": browser_name,
                "executable": executable,
            }
        )
        return None

    def _detect_running_session(self) -> dict[str, Any] | None:
        for port in self.ports:
            version = self._fetch_json(f"http://127.0.0.1:{port}/json/version", timeout_seconds=2)
            if not isinstance(version, dict):
                continue
            browser_name = str(version.get("Browser") or "").split("/", 1)[0].strip().lower() or "chromium"
            session = {
                "updated_at": _utc_now(),
                "status": "running",
                "browser_name": browser_name,
                "port": port,
                "browser_version": str(version.get("Browser") or ""),
                "web_socket_debugger_url": str(version.get("webSocketDebuggerUrl") or ""),
                "command": [],
            }
            self._write_status(session)
            return session
        return None

    def _wait_for_debug_endpoint(self, *, port: int, timeout_seconds: int) -> dict[str, Any] | None:
        deadline = time.monotonic() + max(2, timeout_seconds)
        while time.monotonic() < deadline:
            version = self._fetch_json(f"http://127.0.0.1:{port}/json/version", timeout_seconds=2)
            if isinstance(version, dict):
                return version
            time.sleep(0.4)
        return None

    def _ensure_page_target(
        self,
        *,
        target_url: str,
        title_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        session = self.ensure_session(initial_url=target_url or "about:blank", timeout_seconds=timeout_seconds)
        if session is None:
            return None
        port = int(session.get("port") or 0)
        if port <= 0:
            return None
        matched = self._find_page_target(port=port, target_url=target_url, title_hint=title_hint)
        if matched is not None:
            return matched
        if target_url:
            created_target_id = self._create_page_target(
                browser_ws_url=str(session.get("web_socket_debugger_url") or ""),
                target_url=target_url,
                timeout_seconds=timeout_seconds,
            )
            if created_target_id:
                deadline = time.monotonic() + max(2, timeout_seconds)
                while time.monotonic() < deadline:
                    matched = self._find_page_target(
                        port=port,
                        target_url=target_url,
                        title_hint=title_hint,
                        target_id=created_target_id,
                    )
                    if matched is not None:
                        return matched
                    time.sleep(0.4)
        if target_url or title_hint:
            return None
        return self._find_page_target(port=port, target_url="", title_hint="")

    def _find_page_target(
        self,
        *,
        port: int,
        target_url: str,
        title_hint: str,
        target_id: str = "",
    ) -> dict[str, Any] | None:
        payload = self._fetch_json(f"http://127.0.0.1:{port}/json/list", timeout_seconds=2)
        if not isinstance(payload, list):
            return None
        items = [item for item in payload if isinstance(item, dict) and str(item.get("type") or "") == "page"]
        normalized_title_hint = str(title_hint or "").strip().lower()
        normalized_target_url = str(target_url or "").strip().lower()
        normalized_target_host = self._host_for_target(normalized_target_url)
        best_match: dict[str, Any] | None = None
        best_score = -1
        for item in items:
            item_id = str(item.get("id") or "")
            item_url = str(item.get("url") or "").strip()
            item_title = str(item.get("title") or "").strip()
            if not self._page_matches_target(
                item_id=item_id,
                item_url=item_url,
                item_title=item_title,
                target_id=target_id,
                normalized_target_url=normalized_target_url,
                normalized_target_host=normalized_target_host,
                normalized_title_hint=normalized_title_hint,
            ):
                continue
            score = 0
            if target_id and item_id == target_id:
                score += 200
            if normalized_target_url and item_url.lower() == normalized_target_url:
                score += 150
            if normalized_target_host and normalized_target_host in item_url.lower():
                score += 80
            if normalized_title_hint and normalized_title_hint in item_title.lower():
                score += 60
            if item_url.startswith("http"):
                score += 10
            if score > best_score:
                best_score = score
                best_match = item
        return best_match if best_score >= 0 else None

    def _page_matches_target(
        self,
        *,
        item_id: str,
        item_url: str,
        item_title: str,
        target_id: str,
        normalized_target_url: str,
        normalized_target_host: str,
        normalized_title_hint: str,
    ) -> bool:
        criteria_present = bool(target_id or normalized_target_url or normalized_title_hint)
        if not criteria_present:
            return True
        item_url_lower = item_url.lower()
        item_title_lower = item_title.lower()
        url_matches = False
        title_matches = False
        if normalized_target_url and item_url_lower == normalized_target_url:
            url_matches = True
        elif normalized_target_host and item_url_lower.startswith("http") and normalized_target_host in item_url_lower:
            url_matches = True
        if normalized_title_hint and normalized_title_hint in item_title_lower:
            title_matches = True
        if target_id:
            if item_id != target_id:
                return False
            if normalized_target_url or normalized_title_hint:
                return url_matches or title_matches
            return True
        return url_matches or title_matches

    def _create_page_target(
        self,
        *,
        browser_ws_url: str,
        target_url: str,
        timeout_seconds: int,
    ) -> str:
        if not browser_ws_url:
            return ""
        result = self._call_ws(
            browser_ws_url,
            "Target.createTarget",
            {"url": target_url, "newWindow": True, "background": False},
            timeout_seconds=timeout_seconds,
        )
        if not isinstance(result, dict):
            return ""
        return str(result.get("targetId") or "")

    def _snapshot_target(self, target: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any] | None:
        websocket_url = str(target.get("webSocketDebuggerUrl") or "")
        if not websocket_url:
            return None
        ready = self._evaluate_target(
            websocket_url,
            "document.readyState",
            timeout_seconds=min(5, timeout_seconds),
        )
        if ready is None:
            return None
        deadline = time.monotonic() + max(1, min(5, timeout_seconds))
        while str(ready).strip().lower() not in {"interactive", "complete"} and time.monotonic() < deadline:
            time.sleep(0.2)
            ready = self._evaluate_target(
                websocket_url,
                "document.readyState",
                timeout_seconds=min(5, timeout_seconds),
            )
            if ready is None:
                return None
        snapshot = self._evaluate_target(
            websocket_url,
            self._snapshot_expression(),
            timeout_seconds=timeout_seconds,
        )
        if not isinstance(snapshot, dict):
            return None
        if not str(snapshot.get("url") or "").strip():
            snapshot["url"] = str(target.get("url") or "")
        if not str(snapshot.get("title") or "").strip():
            snapshot["title"] = str(target.get("title") or "")
        return snapshot

    def _evaluate_target(self, websocket_url: str, expression: str, *, timeout_seconds: int) -> Any:
        return self._call_ws(
            websocket_url,
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
            timeout_seconds=timeout_seconds,
        )

    def _call_ws(self, websocket_url: str, method: str, params: dict[str, Any], *, timeout_seconds: int) -> Any:
        if not websocket_url:
            return None
        deadline = time.monotonic() + max(2, timeout_seconds)
        with connect(websocket_url, open_timeout=max(2, timeout_seconds), close_timeout=1, max_size=None) as ws:
            message_id = 1
            ws.send(json.dumps({"id": message_id, "method": method, "params": params}, ensure_ascii=False))
            while time.monotonic() < deadline:
                remaining = max(0.2, deadline - time.monotonic())
                raw = ws.recv(timeout=remaining)
                if not raw:
                    continue
                payload = json.loads(raw)
                if int(payload.get("id") or 0) != message_id:
                    continue
                if "error" in payload:
                    return None
                result = payload.get("result") or {}
                if method == "Runtime.evaluate":
                    value = ((result.get("result") or {}).get("value"))
                    return value
                return result
        return None

    def _observation_evidence(self, snapshot: dict[str, Any], *, target: str, lane: str) -> dict[str, Any]:
        title = str(snapshot.get("title") or "").strip()
        visible_text = str(snapshot.get("visibleText") or "").strip()
        key_points = [str(item).strip() for item in (snapshot.get("keyPoints") or []) if str(item).strip()]
        page_url = str(snapshot.get("url") or target).strip()
        page_hint = title or self._default_title_for_target(page_url)
        snippet = visible_text[:260]
        summary = f"Trang {page_hint} dang hien thi."
        if snippet:
            summary += f" Noi dung chinh: {snippet}"
        return {
            "target": target,
            "observed_url": page_url,
            "window_title": title,
            "summary": summary,
            "visible_text": visible_text,
            "key_points": key_points[:20],
            "forms": dict(snapshot.get("forms") or {}),
            "page_hint": page_hint,
            "visible": bool(visible_text or title),
            "confidence": 0.94,
            "model": lane,
            "via": "browser_cdp",
        }

    def _build_post_action(self, before: dict[str, Any] | None, after: dict[str, Any] | None) -> dict[str, Any]:
        before_title = str((before or {}).get("title") or "").strip()
        before_url = str((before or {}).get("url") or "").strip()
        before_text = str((before or {}).get("visibleText") or "").strip()
        after_title = str((after or {}).get("title") or "").strip()
        after_url = str((after or {}).get("url") or "").strip()
        after_text = str((after or {}).get("visibleText") or "").strip()
        ui_changed = (before_title, before_url, before_text[:1200]) != (after_title, after_url, after_text[:1200])
        summary = ""
        if after is not None:
            page_hint = after_title or self._default_title_for_target(after_url)
            snippet = after_text[:220]
            summary = f"Trang {page_hint} dang hien thi."
            if snippet:
                summary += f" Noi dung chinh: {snippet}"
        return {
            "observed": after is not None,
            "ui_changed": ui_changed,
            "summary": summary,
            "visible_text": after_text,
            "page_hint": after_title or self._default_title_for_target(after_url),
            "confidence": 0.93,
            "model": "browser_cdp",
            "detail": "",
        }

    def _remember_page(self, snapshot: dict[str, Any], *, session: dict[str, Any] | None = None) -> None:
        current = self._read_status()
        if session is not None:
            current.update(session)
        current.update(
            {
                "updated_at": _utc_now(),
                "last_page_url": str(snapshot.get("url") or "").strip(),
                "last_page_title": str(snapshot.get("title") or "").strip(),
            }
        )
        self._write_status(current)

    def _find_browser_executable(self) -> tuple[str, str]:
        for browser_name, candidates in DEBUG_BROWSER_CANDIDATES:
            for candidate in candidates:
                if candidate.exists():
                    return browser_name, str(candidate)
        return "", ""

    def _read_status(self) -> dict[str, Any]:
        if not self.status_path.exists():
            return {}
        try:
            return json.loads(self.status_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_status(self, payload: dict[str, Any]) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.status_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _fetch_json(self, url: str, *, timeout_seconds: int) -> dict[str, Any] | list[Any] | None:
        try:
            with urllib.request.urlopen(url, timeout=timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
            return None

    def _host_for_target(self, target_url: str) -> str:
        parsed = urllib.parse.urlparse(target_url)
        host = str(parsed.netloc or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]
        return host

    def _default_title_for_target(self, target_url: str) -> str:
        return self._host_for_target(target_url) or target_url

    def _label_variants(self, label: str) -> list[str]:
        raw_label = str(label or "").strip()
        if not raw_label:
            return []
        normalized = self._normalize_phrase(raw_label)
        variants = [raw_label]
        for extra in UI_LABEL_VARIANTS.get(normalized, ()):
            if extra not in variants:
                variants.append(extra)
        return variants

    def _normalize_phrase(self, text: str) -> str:
        lowered = str(text or "").lower().strip()
        folded = unicodedata.normalize("NFKD", lowered)
        plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
        return " ".join(plain.split())

    def _snapshot_expression(self) -> str:
        return """
(() => {
  const normalize = (value) => String(value ?? '').replace(/\\s+/g, ' ').trim();
  const items = Array.from(document.querySelectorAll('button, a, input, textarea, select, [role="button"]'))
    .slice(0, 120)
    .map((element) => {
      const label = normalize(
        element.innerText ||
        element.value ||
        element.getAttribute('aria-label') ||
        element.getAttribute('title') ||
        element.getAttribute('placeholder') ||
        element.getAttribute('name') ||
        ''
      );
      return {
        tag: String(element.tagName || '').toLowerCase(),
        label,
        type: normalize(element.getAttribute('type') || ''),
        name: normalize(element.getAttribute('name') || ''),
        placeholder: normalize(element.getAttribute('placeholder') || ''),
        required: Boolean(element.required || element.getAttribute('aria-required') === 'true'),
        checked: Boolean(element.checked),
        options: String(element.tagName || '').toLowerCase() === 'select'
          ? Array.from(element.options || []).map((option) => normalize(option.textContent || option.value || '')).filter(Boolean).slice(0, 40)
          : [],
      };
    })
    .filter((item) => item.label);
  const visibleText = normalize(document.body ? document.body.innerText : '').slice(0, 12000);
  return {
    title: normalize(document.title),
    url: String(location.href || ''),
    visibleText,
    keyPoints: items.slice(0, 20).map((item) => item.label),
    elements: items.slice(0, 40),
    forms: {
      controls: items.slice(0, 80),
      requiredCount: items.filter((item) => item.required).length,
    },
  };
})()
""".strip()

    def _click_expression(self, labels: list[str]) -> str:
        return f"""
(() => {{
  const normalize = (value) => String(value ?? '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const targets = {json.dumps(labels)};
  const normalizedTargets = targets.map((item) => normalize(item)).filter(Boolean);
  const selectors = 'button, a, [role="button"], input[type="button"], input[type="submit"], div[role="button"], span[role="button"]';
  const textOf = (element) => normalize(
    element.innerText ||
    element.value ||
    element.getAttribute('aria-label') ||
    element.getAttribute('title') ||
    ''
  );
  const candidates = Array.from(document.querySelectorAll(selectors));
  const unique = (items) => Array.from(new Set(items)).filter(Boolean);
  let matches = candidates.filter((element) => normalizedTargets.includes(textOf(element)));
  if (!matches.length) {{
    matches = candidates.filter((element) => {{
      const text = textOf(element);
      return text && normalizedTargets.some((target) => text.includes(target) || target.includes(text));
    }});
  }}
  const uniqueMatches = unique(matches);
  if (uniqueMatches.length > 1) {{
    return {{
      clicked: false,
      reason: 'ambiguous',
      alternatives: uniqueMatches
        .map((element) => textOf(element) || String(element.id || element.getAttribute('name') || element.tagName || 'button'))
        .slice(0, 5),
    }};
  }}
  const match = uniqueMatches[0] || null;
  if (!match) {{
    return {{ clicked: false, reason: 'not_found' }};
  }}
  match.scrollIntoView({{ block: 'center', inline: 'center' }});
  if (typeof match.focus === 'function') {{
    match.focus();
  }}
  match.click();
  return {{
    clicked: true,
    tag: String(match.tagName || '').toLowerCase(),
    text: textOf(match),
  }};
}})()
""".strip()

    def _fill_expression(self, labels: list[str], value: str, *, submit: bool) -> str:
        return f"""
(() => {{
  const normalize = (text) => String(text ?? '').replace(/\\s+/g, ' ').trim().toLowerCase();
  const targets = {json.dumps(labels)};
  const normalizedTargets = targets.map((item) => normalize(item)).filter(Boolean);
  const fillValue = {json.dumps(value)};
  const submitAfter = {str(bool(submit)).lower()};
  const textOf = (element) => normalize(
    element.getAttribute('aria-label') ||
    element.getAttribute('placeholder') ||
    element.getAttribute('name') ||
    element.id ||
    element.value ||
    ''
  );
  const labelMatches = [];
  const labels = Array.from(document.querySelectorAll('label'));
  let match = null;
  for (const item of labels) {{
    const labelText = normalize(item.innerText || item.textContent || '');
    if (!labelText || !normalizedTargets.some((target) => labelText.includes(target) || target.includes(labelText))) {{
      continue;
    }}
    if (item.control) {{
      labelMatches.push(item.control);
      continue;
    }}
    const forId = item.getAttribute('for');
    if (forId) {{
      const linked = document.getElementById(forId);
      if (linked) {{
        labelMatches.push(linked);
      }}
    }}
  }}
  const unique = (items) => Array.from(new Set(items)).filter(Boolean);
  if (unique(labelMatches).length > 1) {{
    return {{ filled: false, reason: 'ambiguous', alternatives: unique(labelMatches).map((element) => textOf(element) || String(element.id || element.name || element.tagName || 'field')).slice(0, 5) }};
  }}
  if (unique(labelMatches).length === 1) {{
    match = unique(labelMatches)[0];
  }}
  if (!match) {{
    const matches = Array.from(document.querySelectorAll('input, textarea, select, [contenteditable="true"]')).filter((element) => {{
      const text = textOf(element);
      return text && normalizedTargets.some((target) => text === target || text.includes(target) || target.includes(text));
    }});
    if (matches.length > 1) {{
      return {{ filled: false, reason: 'ambiguous', alternatives: matches.map((element) => textOf(element) || String(element.id || element.name || element.tagName || 'field')).slice(0, 5) }};
    }}
    match = matches[0] || null;
  }}
  if (!match) {{
    return {{ filled: false, reason: 'not_found' }};
  }}
  match.scrollIntoView({{ block: 'center', inline: 'center' }});
  if (typeof match.focus === 'function') {{
    match.focus();
  }}
  if (String(match.tagName || '').toLowerCase() === 'select') {{
    const wanted = normalize(fillValue);
    const option = Array.from(match.options || []).find((item) => normalize(item.value) === wanted || normalize(item.textContent) === wanted);
    if (!option) {{
      return {{ filled: false, reason: 'option_not_found', tag: 'select' }};
    }}
    match.value = option.value;
  }} else if (match.isContentEditable) {{
    match.textContent = fillValue;
  }} else {{
    match.value = fillValue;
  }}
  match.dispatchEvent(new Event('input', {{ bubbles: true }}));
  match.dispatchEvent(new Event('change', {{ bubbles: true }}));
  if (submitAfter) {{
    const form = match.form || (typeof match.closest === 'function' ? match.closest('form') : null);
    if (form) {{
      if (typeof form.requestSubmit === 'function') {{
        form.requestSubmit();
      }} else if (typeof form.submit === 'function') {{
        form.submit();
      }}
    }} else {{
      match.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', code: 'Enter', bubbles: true }}));
      match.dispatchEvent(new KeyboardEvent('keyup', {{ key: 'Enter', code: 'Enter', bubbles: true }}));
    }}
  }}
  return {{
    filled: true,
    tag: String(match.tagName || '').toLowerCase(),
    type: normalize(match.getAttribute('type') || ''),
    submitted: submitAfter,
  }};
}})()
""".strip()
