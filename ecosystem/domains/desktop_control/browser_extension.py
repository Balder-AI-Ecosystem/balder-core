from __future__ import annotations

import json
import os
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4


UI_LABEL_VARIANTS = {
    "tao tai khoan moi": ("create new account", "sign up"),
    "dang nhap": ("log in", "login", "sign in"),
    "email": ("email address", "email address or mobile number", "email or phone number"),
    "mat khau": ("password",),
    "quen mat khau": ("forgot password", "forgotten password"),
}

COMMAND_TERMINAL_STATUSES = {"completed", "blocked", "failed"}
COMMAND_DISPATCHABLE_STATUSES = {"pending"}
COMMAND_INFLIGHT_STATUSES = {"dispatched"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class BrowserExtensionBridge:
    def __init__(
        self,
        *,
        state_dir: Path,
        root_dir: Path,
        session_max_age_seconds: int = 15,
        command_retry_after_seconds: int = 6,
        command_max_dispatch_attempts: int = 3,
    ) -> None:
        self.state_dir = state_dir
        self.root_dir = root_dir
        self.runtime_dir = self.state_dir / "browser_extension"
        self.session_path = self.runtime_dir / "session.json"
        self.commands_path = self.runtime_dir / "commands.json"
        self.health_path = self.runtime_dir / "health.json"
        self.session_max_age_seconds = max(5, int(session_max_age_seconds))
        self.command_retry_after_seconds = max(2, int(command_retry_after_seconds))
        self.command_max_dispatch_attempts = max(1, int(command_max_dispatch_attempts))
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

    def snapshot(self) -> dict[str, Any]:
        session = self._read_json(self.session_path, {})
        health = self._load_health()
        health, health_changed = self._mark_session_disconnected_if_needed(health, session)
        commands = self._load_commands()
        pending_count = sum(1 for item in commands if str(item.get("status") or "") in COMMAND_DISPATCHABLE_STATUSES)
        inflight_count = sum(1 for item in commands if str(item.get("status") or "") in COMMAND_INFLIGHT_STATUSES)
        failed_count = sum(1 for item in commands if str(item.get("status") or "") == "failed")
        available = self._is_session_fresh(session)
        if health_changed:
            self._write_health(health)
        return {
            "updated_at": str(session.get("updated_at") or None),
            "available": available,
            "status": "running" if available else ("stale" if session else "missing"),
            "detail": "Browser extension session is active." if available else "Browser extension session is not active.",
            "session": session,
            "pending_commands": pending_count,
            "inflight_commands": inflight_count,
            "failed_commands": failed_count,
            "session_age_seconds": self._session_age_seconds(session),
            "session_updates": int(health.get("session_updates") or 0),
            "disconnect_count": int(health.get("disconnect_count") or 0),
            "reconnect_count": int(health.get("reconnect_count") or 0),
            "handoff_count": int(health.get("handoff_count") or 0),
            "recovered_commands": int(health.get("recovered_commands") or 0),
            "last_session_event": str(health.get("last_session_event") or ""),
            "last_disconnect_at": health.get("last_disconnect_at"),
            "last_reconnect_at": health.get("last_reconnect_at"),
            "recent_sessions": list(health.get("recent_sessions") or []),
            "health_path": str(self.health_path),
            "path": str(self.runtime_dir),
        }

    def update_session(self, payload: dict[str, Any]) -> dict[str, Any]:
        previous_session = self._read_json(self.session_path, {})
        session = {
            "updated_at": _utc_now(),
            "session_id": str(payload.get("session_id") or "").strip() or "default",
            "browser_name": self._normalize_browser_name(str(payload.get("browser_name") or "chromium")),
            "extension_version": str(payload.get("extension_version") or "").strip(),
            "tab_id": int(payload.get("tab_id") or 0),
            "window_id": int(payload.get("window_id") or 0),
            "url": str(payload.get("url") or "").strip(),
            "title": str(payload.get("title") or "").strip(),
            "visible_text": str(payload.get("visible_text") or "").strip()[:20000],
            "elements": self._sanitize_elements(payload.get("elements") or []),
            "page_language": str(payload.get("page_language") or "").strip(),
            "selection_text": str(payload.get("selection_text") or "").strip()[:4000],
            "user_agent": str(payload.get("user_agent") or "").strip()[:800],
        }
        session_event = self._classify_session_event(previous_session, session)
        commands = self._read_commands()
        commands, recovered_count, commands_changed = self._recover_inflight_commands(
            commands,
            previous_session=previous_session,
            session=session,
            session_event=session_event,
        )
        if commands_changed:
            self._write_commands(commands)
        self._write_json(self.session_path, session)
        health = self._load_health()
        health = self._record_session_update(
            health,
            session=session,
            session_event=session_event,
            recovered_count=recovered_count,
        )
        self._write_health(health)
        session["session_event"] = session_event
        session["recovered_commands"] = recovered_count
        return session

    def next_command(
        self,
        *,
        session_id: str,
        page_url: str,
        page_title: str,
        browser_name: str = "",
        tab_id: int = 0,
        window_id: int = 0,
    ) -> dict[str, Any]:
        items = self._load_commands()
        current_session_key = self._session_key(
            session_id=session_id,
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
        )
        for item in items:
            if not self._command_matches_session(
                item,
                session_id=session_id,
                page_url=page_url,
                page_title=page_title,
                session_key=current_session_key,
            ):
                continue
            now = _utc_now()
            item["status"] = "dispatched"
            item["updated_at"] = now
            item["dispatched_at"] = now
            item["dispatch_count"] = int(item.get("dispatch_count") or 0) + 1
            item["session_id"] = session_id
            if current_session_key:
                item["session_key"] = current_session_key
            if str(browser_name or "").strip():
                item["browser_name"] = str(browser_name or "").strip().lower()
            if int(tab_id or 0) > 0:
                item["tab_id"] = int(tab_id or 0)
            if int(window_id or 0) > 0:
                item["window_id"] = int(window_id or 0)
            self._write_commands(items)
            return item
        return {}

    def complete_command(
        self,
        command_id: str,
        *,
        status: str,
        session_id: str = "",
        detail: str = "",
        evidence: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        items = self._load_commands()
        for item in items:
            if str(item.get("command_id") or "") != command_id:
                continue
            current_status = str(item.get("status") or "").strip()
            if current_status in COMMAND_TERMINAL_STATUSES:
                return item
            now = _utc_now()
            item["status"] = status
            item["updated_at"] = now
            item["completed_at"] = now
            item["session_id"] = session_id or str(item.get("session_id") or "")
            item["detail"] = detail
            item["evidence"] = dict(evidence or {})
            item["failure_category"] = None if status == "completed" else str(item.get("failure_category") or "")
            self._write_commands(items)
            return item
        raise KeyError(f"Browser extension command `{command_id}` was not found.")

    def open_url(self, target_url: str, *, timeout_seconds: int) -> dict[str, Any] | None:
        session = self._read_json(self.session_path, {})
        if not self._is_session_fresh(session):
            return None
        command = self._enqueue_command(
            command_type="navigate",
            payload={"url": target_url},
            target_url=target_url,
            title_hint="",
            session_id=str(session.get("session_id") or ""),
            wait_for_completion=False,
            timeout_seconds=timeout_seconds,
        )
        if command is None:
            return None
        return {
            "opened": True,
            "launcher": "browser_extension",
            "evidence": {
                "url": target_url,
                "session_id": str(session.get("session_id") or ""),
                "command_id": str(command.get("command_id") or ""),
                "via": "browser_extension",
            },
        }

    def observe_page(self, *, target_url: str, title_hint: str, timeout_seconds: int) -> dict[str, Any] | None:
        del timeout_seconds
        session = self._read_json(self.session_path, {})
        if not self._session_matches(session, target_url=target_url, title_hint=title_hint):
            return None
        evidence = self._observation_evidence(session, target=target_url)
        return {
            "status": "completed",
            "detail": "Browser extension observation completed.",
            "evidence": evidence,
        }

    def click_text(self, *, label: str, target_url: str, title_hint: str, timeout_seconds: int) -> dict[str, Any] | None:
        result = self._enqueue_command(
            command_type="click_text",
            payload={"label": label, "label_variants": self._label_variants(label)},
            target_url=target_url,
            title_hint=title_hint,
            wait_for_completion=True,
            timeout_seconds=timeout_seconds,
        )
        if not result:
            return None
        if str(result.get("status") or "") != "completed":
            evidence = dict(result.get("evidence") or {})
            reason = str(evidence.get("reason") or "").strip()
            if reason in {"ambiguous", "option_not_found"}:
                evidence.setdefault("label", label)
                evidence.setdefault("value", value)
                evidence.setdefault("via", "browser_extension")
                if reason == "ambiguous":
                    evidence.setdefault("safety_event", "ambiguous_target")
                return {
                    "status": "blocked",
                    "detail": str(result.get("detail") or "Browser extension fill blocked."),
                    "evidence": evidence,
                    "failure_category": "verification_failed",
                }
            return None
        evidence = dict(result.get("evidence") or {})
        evidence.setdefault("label", label)
        evidence.setdefault("via", "browser_extension")
        evidence.setdefault("model", "browser_extension")
        return {
            "status": "completed",
            "detail": str(result.get("detail") or "Browser extension click completed."),
            "evidence": evidence,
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
        result = self._enqueue_command(
            command_type="fill_field",
            payload={
                "label": label,
                "label_variants": self._label_variants(label),
                "value": value,
                "submit": submit,
            },
            target_url=target_url,
            title_hint=title_hint,
            wait_for_completion=True,
            timeout_seconds=timeout_seconds,
        )
        if not result:
            return None
        if str(result.get("status") or "") != "completed":
            evidence = dict(result.get("evidence") or {})
            reason = str(evidence.get("reason") or "").strip()
            if reason in {"ambiguous", "option_not_found"}:
                evidence.setdefault("label", label)
                evidence.setdefault("value", value)
                evidence.setdefault("via", "browser_extension")
                if reason == "ambiguous":
                    evidence.setdefault("safety_event", "ambiguous_target")
                return {
                    "status": "blocked",
                    "detail": str(result.get("detail") or "Browser extension fill blocked."),
                    "evidence": evidence,
                    "failure_category": "verification_failed",
                }
            return None
        evidence = dict(result.get("evidence") or {})
        evidence.setdefault("label", label)
        evidence.setdefault("value", value)
        evidence.setdefault("submitted", submit)
        evidence.setdefault("via", "browser_extension")
        evidence.setdefault("model", "browser_extension")
        return {
            "status": "completed",
            "detail": str(result.get("detail") or "Browser extension fill completed."),
            "evidence": evidence,
        }

    def _enqueue_command(
        self,
        *,
        command_type: str,
        payload: dict[str, Any],
        target_url: str,
        title_hint: str,
        wait_for_completion: bool,
        timeout_seconds: int,
        session_id: str = "",
    ) -> dict[str, Any] | None:
        session = self._read_json(self.session_path, {})
        if not self._session_matches(session, target_url=target_url, title_hint=title_hint):
            return None
        items = self._load_commands()
        now = datetime.now(timezone.utc)
        resolved_session_id = str(session_id or session.get("session_id") or "").strip()
        resolved_browser_name = self._normalize_browser_name(str(session.get("browser_name") or ""))
        resolved_tab_id = int(session.get("tab_id") or 0)
        resolved_window_id = int(session.get("window_id") or 0)
        timeout_value = max(2, int(timeout_seconds or self.command_retry_after_seconds))
        command = {
            "command_id": f"extcmd-{uuid4().hex[:12]}",
            "created_at": now.isoformat(),
            "updated_at": now.isoformat(),
            "status": "pending",
            "command_type": command_type,
            "target_url": target_url,
            "title_hint": title_hint,
            "payload": payload,
            "session_id": resolved_session_id,
            "session_key": self._session_key(
                session_id=resolved_session_id,
                browser_name=resolved_browser_name,
                tab_id=resolved_tab_id,
                window_id=resolved_window_id,
            ),
            "browser_name": resolved_browser_name,
            "tab_id": resolved_tab_id,
            "window_id": resolved_window_id,
            "dispatch_count": 0,
            "timeout_seconds": timeout_value,
            "max_dispatch_attempts": self.command_max_dispatch_attempts,
            "expires_at": (now + timedelta(seconds=timeout_value)).isoformat(),
            "failure_category": None,
        }
        items.append(command)
        self._write_commands(items)
        if not wait_for_completion:
            return command
        deadline = time.monotonic() + timeout_value
        while time.monotonic() < deadline:
            time.sleep(0.25)
            refreshed = self._find_command(str(command.get("command_id") or ""))
            if refreshed is None:
                return None
            if str(refreshed.get("status") or "") in {"completed", "blocked", "failed"}:
                return refreshed
        return self._mark_command_failed(
            str(command.get("command_id") or ""),
            detail="Timed out waiting for browser extension command completion.",
            failure_category="timeout",
        )

    def _session_matches(self, session: dict[str, Any], *, target_url: str, title_hint: str) -> bool:
        if not self._is_session_fresh(session):
            return False
        session_url = str(session.get("url") or "").strip()
        session_title = str(session.get("title") or "").strip().lower()
        if not target_url and not title_hint:
            return True
        if target_url:
            target_host = self._host_for_target(target_url)
            session_host = self._host_for_target(session_url)
            if target_host and target_host == session_host:
                return True
        if title_hint and title_hint.lower() in session_title:
            return True
        return False

    def _command_matches_session(
        self,
        item: dict[str, Any],
        *,
        session_id: str,
        page_url: str,
        page_title: str,
        session_key: str = "",
    ) -> bool:
        if str(item.get("status") or "") not in COMMAND_DISPATCHABLE_STATUSES:
            return False
        command_type = str(item.get("command_type") or "")
        expected_session = str(item.get("session_id") or "")
        expected_session_key = str(item.get("session_key") or "").strip()
        if expected_session and expected_session != session_id:
            if not expected_session_key or not session_key or expected_session_key != session_key:
                return False
        elif expected_session_key and session_key and expected_session_key != session_key:
            return False
        if command_type == "navigate":
            return True
        target_url = str(item.get("target_url") or "").strip()
        title_hint = str(item.get("title_hint") or "").strip().lower()
        if target_url:
            target_host = self._host_for_target(target_url)
            current_host = self._host_for_target(page_url)
            if target_host and target_host != current_host:
                return False
        if title_hint and title_hint not in str(page_title or "").lower():
            return False
        return True

    def _observation_evidence(self, session: dict[str, Any], *, target: str) -> dict[str, Any]:
        title = str(session.get("title") or "").strip()
        visible_text = str(session.get("visible_text") or "").strip()
        page_url = str(session.get("url") or target).strip()
        snippet = visible_text[:260]
        summary = f"Trang {title or self._host_for_target(page_url) or page_url} dang hien thi."
        if snippet:
            summary += f" Noi dung chinh: {snippet}"
        return {
            "target": target,
            "observed_url": page_url,
            "window_title": title,
            "summary": summary,
            "visible_text": visible_text,
            "key_points": [str(item.get("label") or "").strip() for item in list(session.get("elements") or [])[:20] if str(item.get("label") or "").strip()],
            "forms": {
                "controls": list(session.get("elements") or [])[:80],
                "required_count": sum(1 for item in list(session.get("elements") or []) if bool(item.get("required"))),
            },
            "page_hint": title or self._host_for_target(page_url) or page_url,
            "visible": bool(visible_text or title),
            "confidence": 0.96,
            "model": "browser_extension",
            "via": "browser_extension",
        }

    def _sanitize_elements(self, items: list[Any]) -> list[dict[str, Any]]:
        sanitized: list[dict[str, Any]] = []
        for item in items[:120]:
            if not isinstance(item, dict):
                continue
            sanitized.append(
                {
                    "tag": str(item.get("tag") or "").strip()[:40],
                    "label": str(item.get("label") or "").strip()[:300],
                    "type": str(item.get("type") or "").strip()[:60],
                    "name": str(item.get("name") or "").strip()[:120],
                    "placeholder": str(item.get("placeholder") or "").strip()[:200],
                    "required": bool(item.get("required")),
                    "checked": bool(item.get("checked")),
                    "options": [str(option).strip()[:120] for option in list(item.get("options") or [])[:40] if str(option).strip()],
                }
            )
        return sanitized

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

    def _is_session_fresh(self, session: dict[str, Any], *, max_age_seconds: int | None = None) -> bool:
        age_seconds = self._session_age_seconds(session)
        if age_seconds is None:
            return False
        return age_seconds <= max(5, int(max_age_seconds or self.session_max_age_seconds))

    def _session_age_seconds(self, session: dict[str, Any]) -> float | None:
        updated_at = str(session.get("updated_at") or "").strip()
        if not updated_at:
            return None
        updated = self._parse_datetime(updated_at)
        if updated is None:
            return None
        return round((datetime.now(timezone.utc) - updated).total_seconds(), 3)

    def _host_for_target(self, target_url: str) -> str:
        parsed = urlparse(target_url)
        host = str(parsed.netloc or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]
        return host

    def _normalize_browser_name(self, value: str) -> str:
        return str(value or "").strip().lower()

    def _session_key(
        self,
        *,
        session_id: str,
        browser_name: str,
        tab_id: int,
        window_id: int,
    ) -> str:
        context_key = self._browser_context_key(
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
        )
        if context_key:
            return context_key
        return str(session_id or "").strip()

    def _browser_context_key(
        self,
        *,
        browser_name: str,
        tab_id: int,
        window_id: int,
    ) -> str:
        resolved_browser = self._normalize_browser_name(browser_name)
        resolved_tab_id = int(tab_id or 0)
        resolved_window_id = int(window_id or 0)
        if resolved_browser and resolved_window_id > 0 and resolved_tab_id > 0:
            return f"{resolved_browser}:{resolved_window_id}:{resolved_tab_id}"
        if resolved_browser and resolved_tab_id > 0:
            return f"{resolved_browser}:tab:{resolved_tab_id}"
        if resolved_browser and resolved_window_id > 0:
            return f"{resolved_browser}:window:{resolved_window_id}"
        return ""

    def _browser_context_key_from_payload(self, payload: dict[str, Any]) -> str:
        return self._browser_context_key(
            browser_name=str(payload.get("browser_name") or ""),
            tab_id=int(payload.get("tab_id") or 0),
            window_id=int(payload.get("window_id") or 0),
        )

    def _find_command(self, command_id: str) -> dict[str, Any] | None:
        for item in self._load_commands():
            if str(item.get("command_id") or "") == command_id:
                return item
        return None

    def _load_commands(self) -> list[dict[str, Any]]:
        items = self._read_commands()
        reconciled, changed = self._reconcile_commands(items)
        if changed:
            self._write_commands(reconciled)
        return reconciled

    def _read_commands(self) -> list[dict[str, Any]]:
        payload = self._read_json(self.commands_path, {"items": []})
        return [item for item in list(payload.get("items") or []) if isinstance(item, dict)]

    def _load_health(self) -> dict[str, Any]:
        payload = self._read_json(self.health_path, {})
        if not payload:
            return self._default_health()
        health = self._default_health()
        health.update(payload)
        health["recent_sessions"] = [
            item for item in list(health.get("recent_sessions") or []) if isinstance(item, dict)
        ][:12]
        return health

    def _default_health(self) -> dict[str, Any]:
        return {
            "updated_at": None,
            "connected": False,
            "active_session_id": "",
            "active_session_key": "",
            "session_updates": 0,
            "disconnect_count": 0,
            "reconnect_count": 0,
            "handoff_count": 0,
            "recovered_commands": 0,
            "last_session_event": "",
            "last_disconnect_at": None,
            "last_reconnect_at": None,
            "recent_sessions": [],
        }

    def _write_health(self, payload: dict[str, Any]) -> None:
        self._write_json(self.health_path, payload)

    def _classify_session_event(
        self,
        previous_session: dict[str, Any],
        session: dict[str, Any],
    ) -> str:
        if not previous_session:
            return "initial_session"
        previous_fresh = self._is_session_fresh(previous_session)
        previous_context = self._browser_context_key_from_payload(previous_session)
        current_context = self._browser_context_key_from_payload(session)
        same_browser_context = bool(previous_context and current_context and previous_context == current_context)
        previous_session_id = str(previous_session.get("session_id") or "").strip()
        current_session_id = str(session.get("session_id") or "").strip()
        if not previous_fresh:
            if same_browser_context:
                return "session_reconnect"
            return "session_replace"
        if same_browser_context and previous_session_id != current_session_id:
            return "session_handoff"
        if same_browser_context:
            return "heartbeat"
        return "session_replace"

    def _recover_inflight_commands(
        self,
        items: list[dict[str, Any]],
        *,
        previous_session: dict[str, Any],
        session: dict[str, Any],
        session_event: str,
    ) -> tuple[list[dict[str, Any]], int, bool]:
        if session_event not in {"session_reconnect", "session_handoff"}:
            return items, 0, False
        previous_context = self._browser_context_key_from_payload(previous_session)
        current_context = self._browser_context_key_from_payload(session)
        if not previous_context or previous_context != current_context:
            return items, 0, False
        previous_session_id = str(previous_session.get("session_id") or "").strip()
        current_session_id = str(session.get("session_id") or "").strip()
        now_iso = _utc_now()
        recovered_count = 0
        changed = False
        for item in items:
            if str(item.get("status") or "").strip() not in COMMAND_INFLIGHT_STATUSES:
                continue
            item_context = self._browser_context_key(
                browser_name=str(item.get("browser_name") or ""),
                tab_id=int(item.get("tab_id") or 0),
                window_id=int(item.get("window_id") or 0),
            )
            if item_context:
                if item_context != previous_context:
                    continue
            elif str(item.get("session_id") or "").strip() != previous_session_id:
                continue
            item["status"] = "pending"
            item["updated_at"] = now_iso
            item["session_id"] = current_session_id
            item["session_key"] = self._session_key(
                session_id=current_session_id,
                browser_name=str(session.get("browser_name") or ""),
                tab_id=int(session.get("tab_id") or 0),
                window_id=int(session.get("window_id") or 0),
            )
            item["browser_name"] = self._normalize_browser_name(str(session.get("browser_name") or ""))
            item["tab_id"] = int(session.get("tab_id") or 0)
            item["window_id"] = int(session.get("window_id") or 0)
            item["detail"] = (
                "Requeued browser extension command after session reconnect."
                if session_event == "session_reconnect"
                else "Requeued browser extension command after session handoff."
            )
            item["recovered_at"] = now_iso
            item["recovery_event"] = session_event
            item.pop("dispatched_at", None)
            recovered_count += 1
            changed = True
        return items, recovered_count, changed

    def _record_session_update(
        self,
        health: dict[str, Any],
        *,
        session: dict[str, Any],
        session_event: str,
        recovered_count: int,
    ) -> dict[str, Any]:
        updated = dict(health)
        now_iso = _utc_now()
        updated["updated_at"] = now_iso
        updated["connected"] = True
        updated["active_session_id"] = str(session.get("session_id") or "")
        updated["active_session_key"] = self._session_key(
            session_id=str(session.get("session_id") or ""),
            browser_name=str(session.get("browser_name") or ""),
            tab_id=int(session.get("tab_id") or 0),
            window_id=int(session.get("window_id") or 0),
        )
        updated["session_updates"] = int(updated.get("session_updates") or 0) + 1
        updated["last_session_event"] = session_event
        if session_event == "session_reconnect":
            updated["reconnect_count"] = int(updated.get("reconnect_count") or 0) + 1
            updated["last_reconnect_at"] = now_iso
        elif session_event == "session_handoff":
            updated["handoff_count"] = int(updated.get("handoff_count") or 0) + 1
            updated["last_reconnect_at"] = now_iso
        if recovered_count:
            updated["recovered_commands"] = int(updated.get("recovered_commands") or 0) + recovered_count
        updated["recent_sessions"] = self._append_recent_session(
            updated.get("recent_sessions") or [],
            session=session,
            session_event=session_event,
            recovered_count=recovered_count,
            updated_at=now_iso,
        )
        return updated

    def _mark_session_disconnected_if_needed(
        self,
        health: dict[str, Any],
        session: dict[str, Any],
    ) -> tuple[dict[str, Any], bool]:
        if self._is_session_fresh(session):
            return health, False
        if not bool(health.get("connected")):
            return health, False
        updated = dict(health)
        now_iso = _utc_now()
        updated["updated_at"] = now_iso
        updated["connected"] = False
        updated["last_session_event"] = "session_disconnected"
        updated["last_disconnect_at"] = now_iso
        updated["disconnect_count"] = int(updated.get("disconnect_count") or 0) + 1
        updated["recent_sessions"] = self._append_recent_session(
            updated.get("recent_sessions") or [],
            session=session,
            session_event="session_disconnected",
            recovered_count=0,
            updated_at=now_iso,
        )
        return updated, True

    def _append_recent_session(
        self,
        items: list[dict[str, Any]],
        *,
        session: dict[str, Any],
        session_event: str,
        recovered_count: int,
        updated_at: str,
    ) -> list[dict[str, Any]]:
        entry = {
            "updated_at": updated_at,
            "session_event": session_event,
            "session_id": str(session.get("session_id") or ""),
            "session_key": self._session_key(
                session_id=str(session.get("session_id") or ""),
                browser_name=str(session.get("browser_name") or ""),
                tab_id=int(session.get("tab_id") or 0),
                window_id=int(session.get("window_id") or 0),
            ),
            "browser_name": str(session.get("browser_name") or ""),
            "tab_id": int(session.get("tab_id") or 0),
            "window_id": int(session.get("window_id") or 0),
            "url": str(session.get("url") or ""),
            "title": str(session.get("title") or ""),
            "recovered_commands": int(recovered_count or 0),
        }
        recent = [item for item in list(items or []) if isinstance(item, dict)]
        recent.insert(0, entry)
        return recent[:12]

    def _reconcile_commands(self, items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
        changed = False
        now = datetime.now(timezone.utc)
        now_iso = now.isoformat()
        for item in items:
            status = str(item.get("status") or "").strip()
            if status in COMMAND_TERMINAL_STATUSES:
                continue
            expires_at = self._parse_datetime(str(item.get("expires_at") or ""))
            if expires_at is not None and now >= expires_at:
                self._apply_command_failure(
                    item,
                    detail="Browser extension command expired before completion.",
                    failure_category="timeout",
                    now_iso=now_iso,
                )
                changed = True
                continue
            if status not in COMMAND_INFLIGHT_STATUSES:
                continue
            dispatched_at = self._parse_datetime(str(item.get("dispatched_at") or ""))
            dispatch_count = int(item.get("dispatch_count") or 0)
            max_dispatch_attempts = int(item.get("max_dispatch_attempts") or self.command_max_dispatch_attempts)
            if dispatched_at is None:
                item["status"] = "pending"
                item["updated_at"] = now_iso
                changed = True
                continue
            retry_after_seconds = max(
                2,
                min(int(item.get("timeout_seconds") or self.command_retry_after_seconds), self.command_retry_after_seconds),
            )
            if (now - dispatched_at).total_seconds() < retry_after_seconds:
                continue
            if dispatch_count >= max_dispatch_attempts:
                self._apply_command_failure(
                    item,
                    detail="Browser extension command exceeded dispatch retry limit.",
                    failure_category="timeout",
                    now_iso=now_iso,
                )
                changed = True
                continue
            item["status"] = "pending"
            item["updated_at"] = now_iso
            item["detail"] = "Requeued stale browser extension command after dispatch timeout."
            changed = True
        return items, changed

    def _mark_command_failed(
        self,
        command_id: str,
        *,
        detail: str,
        failure_category: str,
    ) -> dict[str, Any] | None:
        items = self._load_commands()
        now_iso = _utc_now()
        for item in items:
            if str(item.get("command_id") or "") != command_id:
                continue
            current_status = str(item.get("status") or "").strip()
            if current_status in COMMAND_TERMINAL_STATUSES:
                return item
            self._apply_command_failure(
                item,
                detail=detail,
                failure_category=failure_category,
                now_iso=now_iso,
            )
            self._write_commands(items)
            return item
        return None

    def _apply_command_failure(
        self,
        item: dict[str, Any],
        *,
        detail: str,
        failure_category: str,
        now_iso: str,
    ) -> None:
        item["status"] = "failed"
        item["updated_at"] = now_iso
        item["completed_at"] = now_iso
        item["detail"] = detail
        item["failure_category"] = failure_category

    def _parse_datetime(self, raw: str) -> datetime | None:
        value = str(raw or "").strip()
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

    def _write_commands(self, items: list[dict[str, Any]]) -> None:
        self._write_json(self.commands_path, {"updated_at": _utc_now(), "items": items})

    def _read_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        if not path.exists():
            return dict(default)
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                raw = path.read_text(encoding=encoding)
                start = raw.find("{")
                if start == -1:
                    return dict(default)
                candidate = raw[start:]
                parsed, _ = json.JSONDecoder().raw_decode(candidate)
                if isinstance(parsed, dict):
                    return parsed
                return dict(default)
            except UnicodeDecodeError:
                continue
            except (OSError, json.JSONDecodeError):
                return dict(default)
        return dict(default)

    def _write_json(self, path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, ensure_ascii=False, indent=2)
        temp_path = path.with_suffix(f"{path.suffix}.tmp")
        temp_path.write_text(serialized, encoding="utf-8")
        try:
            os.replace(temp_path, path)
        except PermissionError:
            # Windows can transiently reject atomic replace in runtime/tmp when
            # AV/indexing touches the temp file. Fall back to a direct write so
            # extension heartbeats and command queues do not become unusable.
            path.write_text(serialized, encoding="utf-8")
            try:
                temp_path.unlink()
            except OSError:
                pass
