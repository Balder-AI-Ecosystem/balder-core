from __future__ import annotations

import base64
import json
import os
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Any
import hashlib
import urllib.error
import urllib.parse
import urllib.request

from ecosystem.config import get_settings, get_setup_config

try:
    from google.auth.transport.requests import Request as GoogleAuthRequest
    from google.oauth2 import service_account
except Exception:  # pragma: no cover - connector stays usable for OAuth-only installs.
    GoogleAuthRequest = None
    service_account = None


GOOGLE_AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
GOOGLE_DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"
GOOGLE_DRIVE_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
GMAIL_LABELS_URL = "https://gmail.googleapis.com/gmail/v1/users/me/labels"
GMAIL_MESSAGES_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
GMAIL_PROFILE_URL = "https://gmail.googleapis.com/gmail/v1/users/me/profile"
GOOGLE_CALENDAR_LIST_URL = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
GOOGLE_CALENDAR_EVENTS_URL_TEMPLATE = "https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events"
GOOGLE_CALENDAR_EVENT_URL_TEMPLATE = "https://www.googleapis.com/calendar/v3/calendars/{calendar_id}/events/{event_id}"
GOOGLE_OAUTH_SESSION_TTL_SECONDS = 900
GOOGLE_JWT_BEARER_GRANT_TYPE = "urn:ietf:params:oauth:grant-type:jwt-bearer"
SHA256_DIGEST_INFO_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _google_urlopen(request: urllib.request.Request, *, timeout: int):
    """Open Google API/OAuth requests without inheriting broken local proxy env."""
    proxy_env_names = (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    )
    previous_env = {name: os.environ.get(name) for name in proxy_env_names}
    previous_no_proxy = os.environ.get("NO_PROXY")
    previous_no_proxy_lower = os.environ.get("no_proxy")
    previous_opener = urllib.request._opener
    try:
        for name in proxy_env_names:
            os.environ.pop(name, None)
        no_proxy = (
            "localhost,127.0.0.1,::1,"
            "accounts.google.com,oauth2.googleapis.com,www.googleapis.com,gmail.googleapis.com"
        )
        os.environ["NO_PROXY"] = no_proxy
        os.environ["no_proxy"] = no_proxy
        urllib.request._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return urllib.request.urlopen(request, timeout=max(5, int(timeout or 20)))
    finally:
        for name, value in previous_env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        if previous_no_proxy is None:
            os.environ.pop("NO_PROXY", None)
        else:
            os.environ["NO_PROXY"] = previous_no_proxy
        if previous_no_proxy_lower is None:
            os.environ.pop("no_proxy", None)
        else:
            os.environ["no_proxy"] = previous_no_proxy_lower
        urllib.request._opener = previous_opener


def _google_http_error_detail(exc: urllib.error.HTTPError) -> str:
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        raw = ""
    if not raw.strip():
        return "empty error body"
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return raw.strip()[:500]
    error = str(payload.get("error") or "").strip()
    description = str(payload.get("error_description") or payload.get("detail") or "").strip()
    if error and description:
        return f"{error}: {description}"
    return error or description or raw.strip()[:500]


def _env_flag(name: str) -> bool:
    value = str(os.getenv(name, "") or "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def _config_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


class _DerReader:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.offset = 0

    def read_sequence(self) -> bytes:
        return self._read_value(0x30)

    def read_octet_string(self) -> bytes:
        return self._read_value(0x04)

    def read_integer(self) -> int:
        raw = self._read_value(0x02)
        return int.from_bytes(raw, "big", signed=False)

    def _read_value(self, expected_tag: int) -> bytes:
        if self.offset >= len(self.payload):
            raise RuntimeError("Invalid DER payload: unexpected end of data.")
        tag = self.payload[self.offset]
        self.offset += 1
        if tag != expected_tag:
            raise RuntimeError("Invalid DER payload: unexpected tag.")
        length = self._read_length()
        end = self.offset + length
        if end > len(self.payload):
            raise RuntimeError("Invalid DER payload: length exceeds data.")
        value = self.payload[self.offset:end]
        self.offset = end
        return value

    def _read_length(self) -> int:
        if self.offset >= len(self.payload):
            raise RuntimeError("Invalid DER payload: missing length.")
        first = self.payload[self.offset]
        self.offset += 1
        if first < 0x80:
            return first
        length_size = first & 0x7F
        if length_size == 0 or length_size > 4:
            raise RuntimeError("Invalid DER payload: unsupported length.")
        if self.offset + length_size > len(self.payload):
            raise RuntimeError("Invalid DER payload: truncated length.")
        length = int.from_bytes(self.payload[self.offset:self.offset + length_size], "big")
        self.offset += length_size
        return length


@dataclass(frozen=True)
class GoogleConnectorStatus:
    name: str
    label: str
    enabled: bool
    status: str
    auth_status: str
    credentials_path: str
    token_path: str
    credentials_exists: bool
    token_exists: bool
    service_account_path: str
    service_account_exists: bool
    scopes: list[str]
    detail: str


class GoogleWorkspaceConnectorManager:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self._isolated_state_dir = self.state_dir.resolve() != settings.state_dir.resolve()
        self.runtime_dir = self.state_dir / "connectors" / "google_workspace"
        self.path = self.state_dir / "latest_google_workspace_connectors.json"
        self.oauth_path = self.runtime_dir / "oauth_sessions.json"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

    def snapshot(self) -> dict[str, Any]:
        if self.path.exists():
            try:
                payload = json.loads(self.path.read_text(encoding="utf-8-sig"))
                payload["path"] = str(self.path)
                return payload
            except (OSError, json.JSONDecodeError):
                pass
        return self.refresh()

    def refresh(self) -> dict[str, Any]:
        items = self._build_statuses()
        ready_count = sum(1 for item in items if item.status == "ready")
        partial_count = sum(
            1
            for item in items
            if item.status in {"missing_token", "missing_credentials", "blocked"}
        )
        configured_count = sum(
            1
            for item in items
            if item.credentials_exists or item.token_exists or item.service_account_exists
        )
        enabled_count = sum(1 for item in items if item.enabled)
        if ready_count == len(items):
            overall_status = "ready"
        elif configured_count or enabled_count or partial_count:
            overall_status = "partial"
        else:
            overall_status = "missing"
        payload = {
            "updated_at": _utc_now(),
            "overall_status": overall_status,
            "connector_count": len(items),
            "ready_count": ready_count,
            "enabled_count": enabled_count,
            "items": [asdict(item) for item in items],
            "issues": self._issues(items),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def status(self, name: str) -> GoogleConnectorStatus:
        resolved = str(name or "").strip().lower()
        for item in self._build_statuses():
            if item.name == resolved:
                return item
        raise KeyError(f"Unknown Google Workspace connector: {name}")

    def get_access_token(self, name: str, *, allow_refresh: bool = True, timeout_seconds: int = 20) -> str:
        status = self.status(name)
        if status.status != "ready":
            raise RuntimeError(f"{status.label} connector is not ready: {status.detail}")

        if status.auth_status == "service_account":
            return self._service_account_access_token(status, timeout_seconds=timeout_seconds)

        token_path = Path(status.token_path)
        token_payload = self._read_json_path(token_path)
        access_token = str(token_payload.get("access_token") or "").strip()
        if access_token and not self._token_expired(token_payload):
            return access_token
        if allow_refresh and str(token_payload.get("refresh_token") or "").strip():
            refreshed = self._refresh_access_token(
                token_payload=token_payload,
                credentials_path=Path(status.credentials_path),
                token_path=token_path,
                timeout_seconds=timeout_seconds,
            )
            refreshed_access_token = str(refreshed.get("access_token") or "").strip()
            if refreshed_access_token:
                return refreshed_access_token
        if access_token:
            return access_token
        raise RuntimeError(f"{status.label} connector does not have an access token.")

    def start_oauth(
        self,
        name: str,
        *,
        redirect_uri: str | None = None,
        session_ttl_seconds: int = GOOGLE_OAUTH_SESSION_TTL_SECONDS,
    ) -> dict[str, Any]:
        status = self.status(name)
        client_payload = self._client_payload(Path(status.credentials_path))
        client_id = str(client_payload.get("client_id") or "").strip()
        auth_uri = str(client_payload.get("auth_uri") or GOOGLE_AUTH_URI).strip() or GOOGLE_AUTH_URI
        if not client_id:
            raise RuntimeError(f"{status.label} connector is missing client_id in credentials.")
        resolved_redirect_uri = (
            str(redirect_uri or "").strip() or self._default_redirect_uri(client_payload)
        )
        if not resolved_redirect_uri:
            raise RuntimeError(f"{status.label} connector does not define a redirect URI.")

        state = secrets.token_urlsafe(24)
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode("utf-8")).digest()
        ).decode("utf-8").rstrip("=")
        session_statuses = self._oauth_session_statuses(primary_name=status.name)
        requested_scopes = self._combined_scopes(session_statuses)
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=max(60, int(session_ttl_seconds)))
        ).isoformat()
        params = {
            "client_id": client_id,
            "redirect_uri": resolved_redirect_uri,
            "response_type": "code",
            "scope": " ".join(requested_scopes),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        authorization_url = f"{auth_uri}?{urllib.parse.urlencode(params)}"
        sessions = self._read_oauth_sessions()
        sessions[state] = {
            "connector_name": status.name,
            "label": status.label,
            "created_at": _utc_now(),
            "expires_at": expires_at,
            "redirect_uri": resolved_redirect_uri,
            "scope": " ".join(requested_scopes),
            "requested_connectors": [item.name for item in session_statuses],
            "code_verifier": code_verifier,
        }
        self._write_oauth_sessions(sessions)
        return {
            "status": "pending_authorization",
            "connector": status.name,
            "label": status.label,
            "authorization_url": authorization_url,
            "state": state,
            "redirect_uri": resolved_redirect_uri,
            "expires_at": expires_at,
            "scopes": status.scopes,
            "path": str(self.oauth_path),
        }

    def exchange_oauth_code(
        self,
        name: str,
        *,
        code: str,
        state: str,
        redirect_uri: str | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_code = str(code or "").strip()
        resolved_state = str(state or "").strip()
        if not resolved_code:
            raise ValueError("Google Workspace OAuth exchange requires an authorization code.")
        if not resolved_state:
            raise ValueError("Google Workspace OAuth exchange requires a state value.")

        status = self.status(name)
        sessions = self._read_oauth_sessions()
        session = dict(sessions.get(resolved_state) or {})
        if not session:
            raise RuntimeError("OAuth session state is missing or expired.")
        if session.get("connector_name") != status.name:
            raise RuntimeError("OAuth session state does not match the requested connector.")

        expires_at = self._parse_datetime(str(session.get("expires_at") or ""))
        if expires_at and expires_at <= datetime.now(timezone.utc):
            sessions.pop(resolved_state, None)
            self._write_oauth_sessions(sessions)
            raise RuntimeError("OAuth session state has expired.")

        client_payload = self._client_payload(Path(status.credentials_path))
        client_id = str(client_payload.get("client_id") or "").strip()
        client_secret = str(client_payload.get("client_secret") or "").strip()
        token_uri = str(client_payload.get("token_uri") or GOOGLE_TOKEN_URI).strip() or GOOGLE_TOKEN_URI
        resolved_redirect_uri = (
            str(redirect_uri or "").strip() or str(session.get("redirect_uri") or "").strip()
        )
        code_verifier = str(session.get("code_verifier") or "").strip()
        if not client_id or not resolved_redirect_uri or not code_verifier:
            raise RuntimeError("OAuth session is missing client or verifier metadata.")

        body_fields = {
            "client_id": client_id,
            "code": resolved_code,
            "code_verifier": code_verifier,
            "grant_type": "authorization_code",
            "redirect_uri": resolved_redirect_uri,
        }
        if client_secret:
            body_fields["client_secret"] = client_secret
        body = urllib.parse.urlencode(body_fields).encode("utf-8")
        request = urllib.request.Request(
            token_uri,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with _google_urlopen(request, timeout=timeout_seconds) as response:
                token_response = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = _google_http_error_detail(exc)
            raise RuntimeError(f"Google OAuth code exchange failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Google OAuth code exchange failed: {exc.reason}") from exc

        token_path = Path(status.token_path)
        existing_payload = self._read_json_path(token_path)
        access_token = str(token_response.get("access_token") or "").strip()
        if not access_token:
            raise RuntimeError("Google OAuth code exchange did not return an access token.")
        token_payload = {
            "access_token": access_token,
            "refresh_token": str(token_response.get("refresh_token") or existing_payload.get("refresh_token") or "").strip(),
            "scope": str(token_response.get("scope") or session.get("scope") or "").strip(),
            "token_type": str(token_response.get("token_type") or existing_payload.get("token_type") or "Bearer").strip(),
            "created_at": _utc_now(),
        }
        expires_in = int(token_response.get("expires_in") or 0)
        if expires_in > 0:
            token_payload["expiry"] = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
        session_statuses = self._oauth_session_statuses(
            primary_name=status.name,
            requested_connectors=list(session.get("requested_connectors") or []),
        )
        self._write_oauth_tokens(session_statuses, token_payload)
        sessions.pop(resolved_state, None)
        self._write_oauth_sessions(sessions)
        return {
            "status": "authorized",
            "connector": status.name,
            "label": status.label,
            "token_path": str(token_path),
            "token_paths": [str(Path(item.token_path)) for item in session_statuses],
            "snapshot": self.refresh(),
        }

    def oauth_session(self, state: str) -> dict[str, Any]:
        resolved_state = str(state or "").strip()
        if not resolved_state:
            return {}
        sessions = self._read_oauth_sessions()
        session = dict(sessions.get(resolved_state) or {})
        if not session:
            return {}
        return session

    def drive_list_files(
        self,
        *,
        query: str = "",
        page_size: int = 10,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        params = {
            "pageSize": max(1, min(int(page_size), 100)),
            "fields": "files(id,name,mimeType,modifiedTime,webViewLink),nextPageToken",
            "q": str(query or "").strip() or "trashed=false",
        }
        payload = self._authorized_json_request(
            "google_drive",
            GOOGLE_DRIVE_FILES_URL,
            params=params,
            timeout_seconds=timeout_seconds,
        )
        return {
            "query": params["q"],
            "files": list(payload.get("files") or []),
            "next_page_token": payload.get("nextPageToken"),
        }

    def drive_get_file(
        self,
        file_id: str,
        *,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_file_id = str(file_id or "").strip()
        if not resolved_file_id:
            raise ValueError("google_drive get_file requires a file_id target")
        payload = self._authorized_json_request(
            "google_drive",
            f"{GOOGLE_DRIVE_FILES_URL}/{urllib.parse.quote(resolved_file_id)}",
            params={"fields": "id,name,mimeType,modifiedTime,webViewLink,parents,size"},
            timeout_seconds=timeout_seconds,
        )
        return dict(payload)

    def drive_create_text_file(
        self,
        *,
        name: str,
        content: str,
        parent_id: str = "",
        mime_type: str = "text/markdown",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_name = str(name or "").strip()
        resolved_content = str(content or "")
        resolved_parent_id = str(parent_id or "").strip()
        resolved_mime_type = str(mime_type or "").strip() or "text/markdown"
        if not resolved_name:
            raise ValueError("google_drive create_text_file requires a file name")
        metadata: dict[str, Any] = {"name": resolved_name}
        if resolved_parent_id:
            metadata["parents"] = [resolved_parent_id]
        boundary = f"autobot-{secrets.token_hex(12)}"
        body = (
            f"--{boundary}\r\n"
            "Content-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(metadata, ensure_ascii=False)}\r\n"
            f"--{boundary}\r\n"
            f"Content-Type: {resolved_mime_type}; charset=UTF-8\r\n\r\n"
            f"{resolved_content}\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        access_token = self.get_access_token("google_drive", timeout_seconds=timeout_seconds)
        request = urllib.request.Request(
            f"{GOOGLE_DRIVE_UPLOAD_URL}?uploadType=multipart&fields=id,name,mimeType,modifiedTime,webViewLink,parents,size",
            data=body,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": f"multipart/related; boundary={boundary}",
            },
            method="POST",
        )
        try:
            with _google_urlopen(request, timeout=timeout_seconds) as response:
                raw_payload = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise RuntimeError(f"google_drive authorization failed with HTTP {exc.code}.") from exc
            raise RuntimeError(f"google_drive create_text_file failed with HTTP {exc.code}.") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"google_drive create_text_file failed: {exc.reason}") from exc
        return dict(json.loads(raw_payload or "{}"))

    def gmail_list_labels(self, *, timeout_seconds: int = 20) -> dict[str, Any]:
        payload = self._authorized_json_request(
            "gmail",
            GMAIL_LABELS_URL,
            timeout_seconds=timeout_seconds,
        )
        return {"labels": list(payload.get("labels") or [])}

    def gmail_get_profile(self, *, timeout_seconds: int = 20) -> dict[str, Any]:
        payload = self._authorized_json_request(
            "gmail",
            GMAIL_PROFILE_URL,
            timeout_seconds=timeout_seconds,
        )
        return {
            "email_address": str(payload.get("emailAddress") or "").strip(),
            "messages_total": int(payload.get("messagesTotal") or 0),
            "threads_total": int(payload.get("threadsTotal") or 0),
            "history_id": str(payload.get("historyId") or "").strip(),
        }

    def gmail_list_messages(
        self,
        *,
        query: str = "",
        max_results: int = 10,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        params = {
            "maxResults": max(1, min(int(max_results), 100)),
        }
        if str(query or "").strip():
            params["q"] = str(query or "").strip()
        payload = self._authorized_json_request(
            "gmail",
            GMAIL_MESSAGES_URL,
            params=params,
            timeout_seconds=timeout_seconds,
        )
        return {
            "query": str(query or "").strip(),
            "messages": list(payload.get("messages") or []),
            "result_size_estimate": int(payload.get("resultSizeEstimate") or 0),
            "next_page_token": payload.get("nextPageToken"),
        }

    def gmail_get_message(
        self,
        message_id: str,
        *,
        format: str = "metadata",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_message_id = str(message_id or "").strip()
        if not resolved_message_id:
            raise ValueError("gmail get_message requires a message_id target")
        payload = self._authorized_json_request(
            "gmail",
            f"{GMAIL_MESSAGES_URL}/{urllib.parse.quote(resolved_message_id)}",
            params={"format": str(format or "metadata").strip() or "metadata"},
            timeout_seconds=timeout_seconds,
        )
        return dict(payload)

    def gmail_send_message(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        thread_id: str | None = None,
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_to = str(to or "").strip()
        resolved_subject = str(subject or "").strip()
        resolved_body_text = str(body_text or "").strip()
        if not resolved_to:
            raise ValueError("gmail send_message requires a recipient email address")
        if not resolved_subject:
            raise ValueError("gmail send_message requires a subject")
        if not resolved_body_text:
            raise ValueError("gmail send_message requires a body_text payload")

        message = EmailMessage()
        message["To"] = resolved_to
        message["Subject"] = resolved_subject
        if cc:
            resolved_cc = [str(item).strip() for item in cc if str(item).strip()]
            if resolved_cc:
                message["Cc"] = ", ".join(resolved_cc)
        if bcc:
            resolved_bcc = [str(item).strip() for item in bcc if str(item).strip()]
            if resolved_bcc:
                message["Bcc"] = ", ".join(resolved_bcc)
        message["X-Autobot-Channel"] = "office_assistant"
        message.set_content(resolved_body_text)
        request_payload: dict[str, Any] = {
            "raw": base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8"),
        }
        resolved_thread_id = str(thread_id or "").strip()
        if resolved_thread_id:
            request_payload["threadId"] = resolved_thread_id

        payload = self._authorized_json_request(
            "gmail",
            GMAIL_SEND_URL,
            timeout_seconds=timeout_seconds,
            method="POST",
            json_body=request_payload,
        )
        return {
            "id": str(payload.get("id") or "").strip(),
            "thread_id": str(payload.get("threadId") or "").strip(),
            "label_ids": [str(item).strip() for item in list(payload.get("labelIds") or []) if str(item).strip()],
            "to": resolved_to,
            "subject": resolved_subject,
        }

    def calendar_list_calendars(self, *, timeout_seconds: int = 20) -> dict[str, Any]:
        payload = self._authorized_json_request(
            "google_calendar",
            GOOGLE_CALENDAR_LIST_URL,
            timeout_seconds=timeout_seconds,
        )
        return {"calendars": list(payload.get("items") or [])}

    def calendar_list_events(
        self,
        *,
        calendar_id: str = "primary",
        time_min: str | None = None,
        time_max: str | None = None,
        max_results: int = 10,
        query: str = "",
        single_events: bool = True,
        order_by: str = "startTime",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_calendar_id = str(calendar_id or "").strip() or "primary"
        params: dict[str, Any] = {
            "maxResults": max(1, min(int(max_results), 100)),
            "singleEvents": "true" if bool(single_events) else "false",
        }
        if str(order_by or "").strip():
            params["orderBy"] = str(order_by or "").strip()
        if str(time_min or "").strip():
            params["timeMin"] = str(time_min or "").strip()
        if str(time_max or "").strip():
            params["timeMax"] = str(time_max or "").strip()
        if str(query or "").strip():
            params["q"] = str(query or "").strip()
        payload = self._authorized_json_request(
            "google_calendar",
            GOOGLE_CALENDAR_EVENTS_URL_TEMPLATE.format(
                calendar_id=urllib.parse.quote(resolved_calendar_id, safe="")
            ),
            params=params,
            timeout_seconds=timeout_seconds,
        )
        return {
            "calendar_id": resolved_calendar_id,
            "query": str(query or "").strip(),
            "time_min": params.get("timeMin"),
            "time_max": params.get("timeMax"),
            "events": list(payload.get("items") or []),
            "next_page_token": payload.get("nextPageToken"),
        }

    def calendar_get_event(
        self,
        event_id: str,
        *,
        calendar_id: str = "primary",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_event_id = str(event_id or "").strip()
        resolved_calendar_id = str(calendar_id or "").strip() or "primary"
        if not resolved_event_id:
            raise ValueError("google_calendar get_event requires an event_id target")
        payload = self._authorized_json_request(
            "google_calendar",
            GOOGLE_CALENDAR_EVENT_URL_TEMPLATE.format(
                calendar_id=urllib.parse.quote(resolved_calendar_id, safe=""),
                event_id=urllib.parse.quote(resolved_event_id, safe=""),
            ),
            timeout_seconds=timeout_seconds,
        )
        return dict(payload)

    def calendar_create_event(
        self,
        *,
        calendar_id: str = "primary",
        summary: str,
        start: str,
        end: str,
        description: str = "",
        location: str = "",
        attendees: list[str] | None = None,
        timezone: str = "",
        timeout_seconds: int = 20,
    ) -> dict[str, Any]:
        resolved_calendar_id = str(calendar_id or "").strip() or "primary"
        resolved_summary = str(summary or "").strip()
        resolved_start = str(start or "").strip()
        resolved_end = str(end or "").strip()
        if not resolved_summary or not resolved_start or not resolved_end:
            raise ValueError("google_calendar create_event requires summary, start, and end")
        event_body: dict[str, Any] = {
            "summary": resolved_summary,
            "start": {"dateTime": resolved_start},
            "end": {"dateTime": resolved_end},
        }
        resolved_timezone = str(timezone or "").strip()
        if resolved_timezone:
            event_body["start"]["timeZone"] = resolved_timezone
            event_body["end"]["timeZone"] = resolved_timezone
        if str(description or "").strip():
            event_body["description"] = str(description or "").strip()
        if str(location or "").strip():
            event_body["location"] = str(location or "").strip()
        attendee_items = [{"email": str(item).strip()} for item in list(attendees or []) if str(item).strip()]
        if attendee_items:
            event_body["attendees"] = attendee_items
        payload = self._authorized_json_request(
            "google_calendar",
            GOOGLE_CALENDAR_EVENTS_URL_TEMPLATE.format(
                calendar_id=urllib.parse.quote(resolved_calendar_id, safe="")
            ),
            timeout_seconds=timeout_seconds,
            method="POST",
            json_body=event_body,
        )
        return dict(payload)

    def _connector_status(
        self,
        *,
        name: str,
        label: str,
        token_env: str,
        token_filename: str,
        enabled_env: str,
        scopes: list[str],
        service_account_env: str | None = None,
    ) -> GoogleConnectorStatus:
        workspace_setup = self._google_workspace_setup()
        connector_setup = dict(workspace_setup.get(name) or {}) if isinstance(workspace_setup.get(name), dict) else {}
        credentials_path = self._path_from_env(
            "AUTOBOT_GOOGLE_CLIENT_SECRET_PATH",
            self._path_from_setup(
                workspace_setup.get("client_secret_path"),
                self.runtime_dir / "client_secret.json",
            ),
        )
        token_path = self._path_from_env(
            token_env,
            self._path_from_setup(connector_setup.get("token_path"), self.runtime_dir / token_filename),
        )
        service_account_path = self._optional_path_from_env_or_setup(
            service_account_env,
            connector_setup.get("service_account_path"),
        )
        requested = _env_flag(enabled_env) or _config_flag(connector_setup.get("enabled"))
        credentials_exists = credentials_path.exists()
        token_exists = token_path.exists()
        service_account_exists = bool(service_account_path and service_account_path.exists())
        enabled = requested or (credentials_exists and token_exists) or service_account_exists

        if service_account_exists and name == "google_drive":
            service_account_payload = self._read_json_path(service_account_path)
            if self._valid_service_account_payload(service_account_payload):
                status = "ready"
                auth_status = "service_account"
                client_email = str(service_account_payload.get("client_email") or "").strip()
                detail = f"{label} connector service account key is present ({client_email})."
            else:
                status = "blocked"
                auth_status = "invalid_service_account"
                detail = f"{label} connector service account key is missing required fields."
        elif service_account_exists:
            status = "blocked"
            auth_status = "unsupported_service_account"
            detail = f"{label} connector does not support service account auth yet."
        elif credentials_exists and token_exists:
            status = "ready"
            auth_status = "configured"
            detail = f"{label} connector credentials and token are present."
        elif credentials_exists:
            status = "missing_token"
            auth_status = "missing_token"
            detail = f"{label} connector is missing an OAuth token file."
        elif token_exists:
            status = "missing_credentials"
            auth_status = "missing_credentials"
            detail = f"{label} connector has a token file but client credentials are missing."
        elif requested:
            status = "blocked"
            auth_status = "not_configured"
            detail = f"{label} connector was requested but credentials have not been configured."
        else:
            status = "disabled"
            auth_status = "not_configured"
            detail = f"{label} connector has not been configured yet."

        return GoogleConnectorStatus(
            name=name,
            label=label,
            enabled=enabled,
            status=status,
            auth_status=auth_status,
            credentials_path=str(credentials_path),
            token_path=str(token_path),
            credentials_exists=credentials_exists,
            token_exists=token_exists,
            service_account_path=str(service_account_path or ""),
            service_account_exists=service_account_exists,
            scopes=scopes,
            detail=detail,
        )

    def _build_statuses(self) -> list[GoogleConnectorStatus]:
        return [
            self._connector_status(
                name="google_drive",
                label="Google Drive",
                token_env="AUTOBOT_GOOGLE_DRIVE_TOKEN_PATH",
                token_filename="drive_token.json",
                enabled_env="AUTOBOT_GOOGLE_DRIVE_ENABLED",
                scopes=["https://www.googleapis.com/auth/drive"],
                service_account_env="AUTOBOT_GOOGLE_DRIVE_SERVICE_ACCOUNT_PATH",
            ),
            self._connector_status(
                name="gmail",
                label="Gmail",
                token_env="AUTOBOT_GMAIL_TOKEN_PATH",
                token_filename="gmail_token.json",
                enabled_env="AUTOBOT_GMAIL_ENABLED",
                scopes=["https://www.googleapis.com/auth/gmail.modify"],
            ),
            self._connector_status(
                name="google_calendar",
                label="Google Calendar",
                token_env="AUTOBOT_GOOGLE_CALENDAR_TOKEN_PATH",
                token_filename="calendar_token.json",
                enabled_env="AUTOBOT_GOOGLE_CALENDAR_ENABLED",
                scopes=["https://www.googleapis.com/auth/calendar.readonly"],
            ),
        ]

    def _oauth_session_statuses(
        self,
        *,
        primary_name: str,
        requested_connectors: list[str] | None = None,
    ) -> list[GoogleConnectorStatus]:
        statuses = {item.name: item for item in self._build_statuses()}
        ordered_names: list[str] = []
        for name in list(requested_connectors or []):
            resolved = str(name or "").strip().lower()
            if resolved and resolved in statuses and resolved not in ordered_names:
                ordered_names.append(resolved)
        if primary_name not in ordered_names:
            ordered_names.insert(0, primary_name)
        for item in statuses.values():
            if item.name in ordered_names:
                continue
            if item.auth_status == "service_account":
                continue
            if not item.enabled:
                continue
            if item.credentials_path != statuses[primary_name].credentials_path:
                continue
            ordered_names.append(item.name)
        return [statuses[name] for name in ordered_names if name in statuses]

    def _combined_scopes(self, statuses: list[GoogleConnectorStatus]) -> list[str]:
        combined: list[str] = []
        for item in statuses:
            for scope in list(item.scopes or []):
                if scope not in combined:
                    combined.append(scope)
        return combined

    def _write_oauth_tokens(
        self,
        statuses: list[GoogleConnectorStatus],
        token_payload: dict[str, Any],
    ) -> None:
        serialized = json.dumps(token_payload, ensure_ascii=False, indent=2)
        for item in statuses:
            token_path = Path(item.token_path)
            token_path.parent.mkdir(parents=True, exist_ok=True)
            token_path.write_text(serialized, encoding="utf-8")

    def _path_from_env(self, env_name: str, default_path: Path) -> Path:
        if self._isolated_state_dir and default_path.exists():
            return default_path
        raw = str(os.getenv(env_name, "") or "").strip()
        if not raw:
            return default_path
        return self._resolve_path(raw)

    def _optional_path_from_env(self, env_name: str | None) -> Path | None:
        if not env_name:
            return None
        raw = str(os.getenv(env_name, "") or "").strip()
        if not raw:
            return None
        return self._resolve_path(raw)

    def _optional_path_from_env_or_setup(self, env_name: str | None, setup_value: Any) -> Path | None:
        env_path = self._optional_path_from_env(env_name)
        if env_path is not None:
            return env_path
        raw = str(setup_value or "").strip()
        if not raw:
            return None
        return self._resolve_path(raw)

    def _path_from_setup(self, setup_value: Any, default_path: Path) -> Path:
        if self._isolated_state_dir and default_path.exists():
            return default_path
        raw = str(setup_value or "").strip()
        if not raw:
            return default_path
        return self._resolve_path(raw)

    def _resolve_path(self, raw: str) -> Path:
        path = Path(raw).expanduser()
        if path.is_absolute():
            return path.resolve()
        return (get_settings().root_dir / path).resolve()

    def _google_workspace_setup(self) -> dict[str, Any]:
        payload = get_setup_config()
        office_cfg = payload.get("office") if isinstance(payload, dict) else {}
        workspace_cfg = dict(office_cfg.get("google_workspace") or {}) if isinstance(office_cfg, dict) else {}
        return workspace_cfg

    def _read_json_path(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _client_payload(self, credentials_path: Path) -> dict[str, Any]:
        credentials_payload = self._read_json_path(credentials_path)
        client_payload = credentials_payload.get("installed") or credentials_payload.get("web") or {}
        if not client_payload:
            raise RuntimeError("Google Workspace credentials are missing or invalid.")
        return dict(client_payload)

    def _valid_service_account_payload(self, payload: dict[str, Any]) -> bool:
        return (
            str(payload.get("type") or "").strip() == "service_account"
            and bool(str(payload.get("client_email") or "").strip())
            and bool(str(payload.get("private_key") or "").strip())
            and bool(str(payload.get("token_uri") or "").strip())
        )

    def _service_account_access_token(
        self,
        status: GoogleConnectorStatus,
        *,
        timeout_seconds: int,
    ) -> str:
        if service_account is None or GoogleAuthRequest is None:
            return self._service_account_access_token_with_jwt(status, timeout_seconds=timeout_seconds)
        service_account_path = Path(status.service_account_path)
        credentials = service_account.Credentials.from_service_account_file(
            str(service_account_path),
            scopes=status.scopes,
        )
        request = GoogleAuthRequest(timeout=max(5, int(timeout_seconds or 20)))
        credentials.refresh(request)
        access_token = str(credentials.token or "").strip()
        if not access_token:
            raise RuntimeError(f"{status.label} service account auth did not return an access token.")
        return access_token

    def _service_account_access_token_with_jwt(
        self,
        status: GoogleConnectorStatus,
        *,
        timeout_seconds: int,
    ) -> str:
        service_account_payload = self._read_json_path(Path(status.service_account_path))
        token_uri = str(service_account_payload.get("token_uri") or GOOGLE_TOKEN_URI).strip() or GOOGLE_TOKEN_URI
        client_email = str(service_account_payload.get("client_email") or "").strip()
        private_key = str(service_account_payload.get("private_key") or "").strip()
        if not client_email or not private_key:
            raise RuntimeError(f"{status.label} service account key is missing client_email or private_key.")

        now = int(datetime.now(timezone.utc).timestamp())
        assertion = self._service_account_jwt(
            private_key_pem=private_key,
            header={"alg": "RS256", "typ": "JWT"},
            claims={
                "iss": client_email,
                "scope": " ".join(status.scopes),
                "aud": token_uri,
                "iat": now,
                "exp": now + 3600,
            },
        )
        body = urllib.parse.urlencode(
            {
                "grant_type": GOOGLE_JWT_BEARER_GRANT_TYPE,
                "assertion": assertion,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            token_uri,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with _google_urlopen(request, timeout=timeout_seconds) as response:
                token_payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{status.label} service account token exchange failed with HTTP {exc.code}.") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{status.label} service account token exchange failed: {exc.reason}") from exc

        access_token = str(token_payload.get("access_token") or "").strip()
        if not access_token:
            raise RuntimeError(f"{status.label} service account token exchange did not return an access token.")
        return access_token

    def _service_account_jwt(
        self,
        *,
        private_key_pem: str,
        header: dict[str, Any],
        claims: dict[str, Any],
    ) -> str:
        encoded_header = self._base64url_json(header)
        encoded_claims = self._base64url_json(claims)
        signing_input = f"{encoded_header}.{encoded_claims}".encode("ascii")
        n, d = self._rsa_private_numbers_from_pkcs8_pem(private_key_pem)
        signature = self._rsa_sha256_pkcs1_v1_5_sign(signing_input, n=n, d=d)
        return f"{encoded_header}.{encoded_claims}.{self._base64url_bytes(signature)}"

    def _base64url_json(self, payload: dict[str, Any]) -> str:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        return self._base64url_bytes(raw)

    def _base64url_bytes(self, payload: bytes) -> str:
        return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")

    def _rsa_sha256_pkcs1_v1_5_sign(self, payload: bytes, *, n: int, d: int) -> bytes:
        digest_info = SHA256_DIGEST_INFO_PREFIX + hashlib.sha256(payload).digest()
        key_size = (n.bit_length() + 7) // 8
        padding_size = key_size - len(digest_info) - 3
        if padding_size < 8:
            raise RuntimeError("Google service account RSA key is too small.")
        encoded_message = b"\x00\x01" + (b"\xff" * padding_size) + b"\x00" + digest_info
        signature_number = pow(int.from_bytes(encoded_message, "big"), d, n)
        return signature_number.to_bytes(key_size, "big")

    def _rsa_private_numbers_from_pkcs8_pem(self, private_key_pem: str) -> tuple[int, int]:
        der = self._pem_to_der(private_key_pem)
        reader = _DerReader(der)
        private_key_info = _DerReader(reader.read_sequence())
        private_key_info.read_integer()
        private_key_info.read_sequence()
        rsa_private_key = _DerReader(_DerReader(private_key_info.read_octet_string()).read_sequence())
        rsa_private_key.read_integer()
        n = rsa_private_key.read_integer()
        rsa_private_key.read_integer()
        d = rsa_private_key.read_integer()
        return n, d

    def _pem_to_der(self, private_key_pem: str) -> bytes:
        lines = [
            line.strip()
            for line in private_key_pem.replace("\\n", "\n").splitlines()
            if line.strip() and not line.startswith("-----")
        ]
        if not lines:
            raise RuntimeError("Google service account private_key is empty.")
        return base64.b64decode("".join(lines))

    def _default_redirect_uri(self, client_payload: dict[str, Any]) -> str:
        redirect_uris = [
            str(item).strip()
            for item in list(client_payload.get("redirect_uris") or [])
            if str(item).strip()
        ]
        if redirect_uris:
            return redirect_uris[0]
        return "http://localhost"

    def _read_oauth_sessions(self) -> dict[str, dict[str, Any]]:
        payload = self._read_json_path(self.oauth_path)
        items = payload.get("items") or {}
        now = datetime.now(timezone.utc)
        sessions: dict[str, dict[str, Any]] = {}
        for state, session in dict(items).items():
            expiry = self._parse_datetime(str(dict(session).get("expires_at") or ""))
            if expiry and expiry <= now:
                continue
            sessions[str(state)] = dict(session)
        return sessions

    def _write_oauth_sessions(self, sessions: dict[str, dict[str, Any]]) -> None:
        payload = {
            "updated_at": _utc_now(),
            "items": sessions,
        }
        self.oauth_path.parent.mkdir(parents=True, exist_ok=True)
        self.oauth_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _token_expired(self, payload: dict[str, Any]) -> bool:
        expiry = self._parse_datetime(str(payload.get("expiry") or payload.get("expires_at") or ""))
        if expiry is None:
            return False
        return expiry <= datetime.now(timezone.utc) + timedelta(seconds=30)

    def _parse_datetime(self, raw: str) -> datetime | None:
        value = str(raw or "").strip()
        if not value:
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

    def _refresh_access_token(
        self,
        *,
        token_payload: dict[str, Any],
        credentials_path: Path,
        token_path: Path,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        credentials_payload = self._read_json_path(credentials_path)
        client_payload = credentials_payload.get("installed") or credentials_payload.get("web") or {}
        client_id = str(client_payload.get("client_id") or "").strip()
        client_secret = str(client_payload.get("client_secret") or "").strip()
        refresh_token = str(token_payload.get("refresh_token") or "").strip()
        token_uri = str(client_payload.get("token_uri") or GOOGLE_TOKEN_URI).strip()
        if not client_id or not client_secret or not refresh_token:
            raise RuntimeError("Google connector is missing client credentials or refresh token.")

        body = urllib.parse.urlencode(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            token_uri,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        try:
            with _google_urlopen(request, timeout=timeout_seconds) as response:
                refreshed = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = _google_http_error_detail(exc)
            raise RuntimeError(f"Google token refresh failed with HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Google token refresh failed: {exc.reason}") from exc

        token_payload["access_token"] = str(refreshed.get("access_token") or "").strip()
        token_payload["token_type"] = str(refreshed.get("token_type") or token_payload.get("token_type") or "Bearer")
        expires_in = int(refreshed.get("expires_in") or 0)
        if expires_in > 0:
            token_payload["expiry"] = (datetime.now(timezone.utc) + timedelta(seconds=expires_in)).isoformat()
        token_path.parent.mkdir(parents=True, exist_ok=True)
        token_path.write_text(json.dumps(token_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return token_payload

    def _authorized_json_request(
        self,
        connector_name: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        method: str = "GET",
        json_body: dict[str, Any] | None = None,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        access_token = self.get_access_token(connector_name, timeout_seconds=timeout_seconds)
        query = urllib.parse.urlencode(
            {
                key: value
                for key, value in (params or {}).items()
                if value is not None and str(value) != ""
            },
            doseq=True,
        )
        request_url = f"{url}?{query}" if query else url
        request_headers = {"Authorization": f"Bearer {access_token}"}
        request_data = None
        resolved_method = str(method or "GET").strip().upper() or "GET"
        if json_body is not None:
            request_headers["Content-Type"] = "application/json"
            request_data = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            request_url,
            data=request_data,
            headers=request_headers,
            method=resolved_method,
        )
        try:
            with _google_urlopen(request, timeout=timeout_seconds) as response:
                raw_payload = response.read().decode("utf-8")
                if not raw_payload.strip():
                    return {}
                return json.loads(raw_payload)
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                raise RuntimeError(f"{connector_name} authorization failed with HTTP {exc.code}.") from exc
            raise RuntimeError(f"{connector_name} request failed with HTTP {exc.code}.") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{connector_name} request failed: {exc.reason}") from exc

    def _issues(self, items: list[GoogleConnectorStatus]) -> list[str]:
        issues: list[str] = []
        for item in items:
            if item.status == "ready":
                continue
            issues.append(f"{item.name}:{item.status}")
        return issues
