import base64
import json
import shutil
import unittest
import uuid
from unittest.mock import patch

from ecosystem.config import get_settings, get_setup_config
from ecosystem.domains.connectors import GoogleWorkspaceConnectorManager


class _FakeResponse:
    def __init__(self, payload: str) -> None:
        self._payload = payload.encode("utf-8")

    def read(self) -> bytes:
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class GoogleWorkspaceConnectorManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self._env_patcher = patch.dict(
            "os.environ",
            {
                "AUTOBOT_GOOGLE_CLIENT_SECRET_PATH": "",
                "AUTOBOT_SETUP_CONFIG_PATH": "__missing_javis_setup_for_tests__.json",
                "AUTOBOT_GOOGLE_DRIVE_SERVICE_ACCOUNT_PATH": "",
                "AUTOBOT_GOOGLE_DRIVE_TOKEN_PATH": "",
                "AUTOBOT_GMAIL_TOKEN_PATH": "",
                "AUTOBOT_GOOGLE_CALENDAR_TOKEN_PATH": "",
                "AUTOBOT_GOOGLE_DRIVE_ENABLED": "",
                "AUTOBOT_GMAIL_ENABLED": "",
                "AUTOBOT_GOOGLE_CALENDAR_ENABLED": "",
            },
            clear=False,
        )
        self._env_patcher.start()
        get_setup_config.cache_clear()

    def tearDown(self) -> None:
        self._env_patcher.stop()
        get_setup_config.cache_clear()
        super().tearDown()

    def test_refresh_reports_missing_connectors_by_default(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)

            payload = manager.refresh()

            self.assertEqual(payload["overall_status"], "missing")
            self.assertEqual(payload["connector_count"], 3)
            self.assertEqual(payload["ready_count"], 0)
            statuses = {item["name"]: item["status"] for item in payload["items"]}
            self.assertEqual(statuses["google_drive"], "disabled")
            self.assertEqual(statuses["gmail"], "disabled")
            self.assertEqual(statuses["google_calendar"], "disabled")
            self.assertTrue((state_dir / "latest_google_workspace_connectors.json").exists())
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_refresh_reports_partial_when_only_credentials_exist(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            credentials_path = state_dir / "connectors" / "google_workspace" / "client_secret.json"
            credentials_path.parent.mkdir(parents=True, exist_ok=True)
            credentials_path.write_text('{"installed": {}}', encoding="utf-8")

            payload = manager.refresh()

            self.assertEqual(payload["overall_status"], "partial")
            statuses = {item["name"]: item["status"] for item in payload["items"]}
            self.assertEqual(statuses["google_drive"], "missing_token")
            self.assertEqual(statuses["gmail"], "missing_token")
            self.assertEqual(statuses["google_calendar"], "missing_token")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_refresh_reports_ready_when_credentials_and_tokens_exist(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"token": "drive"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"token": "gmail"}', encoding="utf-8")
            (connector_dir / "calendar_token.json").write_text('{"token": "calendar"}', encoding="utf-8")

            payload = manager.refresh()

            self.assertEqual(payload["overall_status"], "ready")
            self.assertEqual(payload["ready_count"], 3)
            statuses = {item["name"]: item["status"] for item in payload["items"]}
            self.assertEqual(statuses["google_drive"], "ready")
            self.assertEqual(statuses["gmail"], "ready")
            self.assertEqual(statuses["google_calendar"], "ready")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_drive_service_account_key_marks_drive_ready(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            service_account_path = state_dir / "drive_service_account.json"
            service_account_path.parent.mkdir(parents=True, exist_ok=True)
            service_account_path.write_text(
                json.dumps(
                    {
                        "type": "service_account",
                        "client_email": "drive@test-project.iam.gserviceaccount.com",
                        "private_key": "-----BEGIN PRIVATE KEY-----\\nabc\\n-----END PRIVATE KEY-----\\n",
                        "token_uri": "https://oauth2.googleapis.com/token",
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict(
                "os.environ",
                {"AUTOBOT_GOOGLE_DRIVE_SERVICE_ACCOUNT_PATH": str(service_account_path)},
                clear=False,
            ):
                manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)

                payload = manager.refresh()

            items = {item["name"]: item for item in payload["items"]}
            self.assertEqual(items["google_drive"]["status"], "ready")
            self.assertEqual(items["google_drive"]["auth_status"], "service_account")
            self.assertTrue(items["google_drive"]["service_account_exists"])
            self.assertEqual(payload["overall_status"], "partial")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_setup_config_can_provide_drive_service_account_path(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            service_account_path = state_dir / "drive_service_account.json"
            setup_path = state_dir / "javis_setup.json"
            service_account_path.parent.mkdir(parents=True, exist_ok=True)
            service_account_path.write_text(
                json.dumps(
                    {
                        "type": "service_account",
                        "client_email": "drive@test-project.iam.gserviceaccount.com",
                        "private_key": "-----BEGIN PRIVATE KEY-----\\nabc\\n-----END PRIVATE KEY-----\\n",
                        "token_uri": "https://oauth2.googleapis.com/token",
                    }
                ),
                encoding="utf-8",
            )
            setup_path.write_text(
                json.dumps(
                    {
                        "office": {
                            "google_workspace": {
                                "google_drive": {
                                    "enabled": True,
                                    "service_account_path": str(service_account_path),
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"AUTOBOT_SETUP_CONFIG_PATH": str(setup_path)}, clear=False):
                get_setup_config.cache_clear()
                manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)

                status = manager.status("google_drive")

            self.assertEqual(status.status, "ready")
            self.assertEqual(status.auth_status, "service_account")
        finally:
            get_setup_config.cache_clear()
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_drive_list_files_uses_bearer_token_request(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {"client_id": "abc", "client_secret": "def"}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive-token"}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail-token"}', encoding="utf-8")

            captured: list[object] = []

            def fake_urlopen(request, timeout=0):
                del timeout
                captured.append(request)
                return _FakeResponse('{"files": [{"id": "file-1", "name": "Spec"}]}')

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.drive_list_files(query="name contains 'Spec'", page_size=5)

            self.assertEqual(payload["files"][0]["id"], "file-1")
            request = captured[0]
            self.assertIn("pageSize=5", request.full_url)
            self.assertIn("name+contains", request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer drive-token")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_drive_create_text_file_posts_multipart_upload(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {"client_id": "abc", "client_secret": "def"}}', encoding="utf-8")
            (connector_dir / "drive_token.json").write_text('{"access_token": "drive-token"}', encoding="utf-8")

            captured: list[object] = []

            def fake_urlopen(request, timeout=0):
                del timeout
                captured.append(request)
                return _FakeResponse('{"id": "file-2", "name": "Report.md", "mimeType": "text/markdown", "webViewLink": "https://drive.google.com/file-2"}')

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.drive_create_text_file(name="Report.md", content="# Report", parent_id="folder-1")

            self.assertEqual(payload["id"], "file-2")
            request = captured[0]
            self.assertIn("uploadType=multipart", request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer drive-token")
            self.assertIn("multipart/related", request.get_header("Content-type"))
            self.assertIn(b'"name": "Report.md"', request.data)
            self.assertIn(b"# Report", request.data)
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_gmail_get_profile_returns_email_address(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text('{"installed": {"client_id": "abc", "client_secret": "def"}}', encoding="utf-8")
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail-token"}', encoding="utf-8")

            def fake_urlopen(request, timeout=0):
                del timeout
                self.assertEqual(request.get_header("Authorization"), "Bearer gmail-token")
                return _FakeResponse('{"emailAddress": "javis@example.com", "messagesTotal": 10, "threadsTotal": 4, "historyId": "99"}')

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.gmail_get_profile()

            self.assertEqual(payload["email_address"], "javis@example.com")
            self.assertEqual(payload["messages_total"], 10)
            self.assertEqual(payload["threads_total"], 4)
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_get_access_token_refreshes_expired_token(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "client_secret": "def", "token_uri": "https://oauth2.googleapis.com/token"}}',
                encoding="utf-8",
            )
            (connector_dir / "drive_token.json").write_text(
                '{"access_token": "old-token", "refresh_token": "refresh-me", "expiry": "2000-01-01T00:00:00+00:00"}',
                encoding="utf-8",
            )
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail-token"}', encoding="utf-8")

            def fake_urlopen(request, timeout=0):
                del timeout
                self.assertIn("oauth2.googleapis.com/token", request.full_url)
                return _FakeResponse('{"access_token": "new-token", "token_type": "Bearer", "expires_in": 3600}')

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                access_token = manager.get_access_token("google_drive")

            self.assertEqual(access_token, "new-token")
            token_payload = (connector_dir / "drive_token.json").read_text(encoding="utf-8")
            self.assertIn("new-token", token_payload)
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_calendar_list_events_uses_primary_calendar_and_bearer_token(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "client_secret": "def"}}',
                encoding="utf-8",
            )
            (connector_dir / "calendar_token.json").write_text('{"access_token": "calendar-token"}', encoding="utf-8")

            captured: list[object] = []

            def fake_urlopen(request, timeout=0):
                del timeout
                captured.append(request)
                return _FakeResponse(
                    '{"items": [{"id": "event-1", "summary": "Standup", "start": {"dateTime": "2026-04-15T09:00:00Z"}}]}'
                )

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.calendar_list_events(
                    time_min="2026-04-15T00:00:00Z",
                    time_max="2026-04-16T00:00:00Z",
                    max_results=5,
                )

            self.assertEqual(payload["events"][0]["id"], "event-1")
            request = captured[0]
            self.assertIn("/calendars/primary/events", request.full_url)
            self.assertIn("timeMin=2026-04-15T00%3A00%3A00Z", request.full_url)
            self.assertIn("maxResults=5", request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer calendar-token")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_calendar_get_event_targets_event_endpoint(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "client_secret": "def"}}',
                encoding="utf-8",
            )
            (connector_dir / "calendar_token.json").write_text('{"access_token": "calendar-token"}', encoding="utf-8")

            captured: list[object] = []

            def fake_urlopen(request, timeout=0):
                del timeout
                captured.append(request)
                return _FakeResponse('{"id": "event-99", "summary": "Review"}')

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.calendar_get_event("event-99", calendar_id="primary")

            self.assertEqual(payload["id"], "event-99")
            request = captured[0]
            self.assertIn("/calendars/primary/events/event-99", request.full_url)
            self.assertEqual(request.get_header("Authorization"), "Bearer calendar-token")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_gmail_send_message_posts_raw_message_payload(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "client_secret": "def"}}',
                encoding="utf-8",
            )
            (connector_dir / "gmail_token.json").write_text('{"access_token": "gmail-token"}', encoding="utf-8")

            captured: list[object] = []

            def fake_urlopen(request, timeout=0):
                del timeout
                captured.append(request)
                return _FakeResponse('{"id": "sent-1", "threadId": "thread-1", "labelIds": ["SENT"]}')

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.gmail_send_message(
                    to="a3ddesign84@gmail.com",
                    subject="Office send test",
                    body_text="This is a test email from JARVIS.",
                )

            self.assertEqual(payload["id"], "sent-1")
            request = captured[0]
            self.assertIn("/messages/send", request.full_url)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer gmail-token")
            body = json.loads(request.data.decode("utf-8"))
            raw_message = base64.urlsafe_b64decode(body["raw"].encode("utf-8")).decode("utf-8")
            self.assertIn("To: a3ddesign84@gmail.com", raw_message)
            self.assertIn("Subject: Office send test", raw_message)
            self.assertIn("This is a test email from JARVIS.", raw_message)
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_start_oauth_builds_authorization_url_and_persists_session(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth", "redirect_uris": ["http://localhost:8765/callback"]}}',
                encoding="utf-8",
            )

            payload = manager.start_oauth("google_drive")

            self.assertEqual(payload["status"], "pending_authorization")
            self.assertEqual(payload["connector"], "google_drive")
            self.assertIn("client_id=abc", payload["authorization_url"])
            self.assertIn("redirect_uri=http%3A%2F%2Flocalhost%3A8765%2Fcallback", payload["authorization_url"])
            self.assertIn("code_challenge=", payload["authorization_url"])
            oauth_payload = json.loads((connector_dir / "oauth_sessions.json").read_text(encoding="utf-8"))
            self.assertIn(payload["state"], oauth_payload["items"])
            self.assertEqual(
                oauth_payload["items"][payload["state"]]["redirect_uri"],
                "http://localhost:8765/callback",
            )
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_start_oauth_includes_enabled_connector_scopes_for_incremental_auth(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth", "redirect_uris": ["http://localhost:8765/callback"]}}',
                encoding="utf-8",
            )
            setup_path = state_dir / "javis_setup.json"
            setup_path.write_text(
                json.dumps(
                    {
                        "office": {
                            "google_workspace": {
                                "client_secret_path": str(connector_dir / "client_secret.json"),
                                "google_drive": {"enabled": True, "token_path": str(connector_dir / "drive_token.json")},
                                "gmail": {"enabled": True, "token_path": str(connector_dir / "gmail_token.json")},
                                "google_calendar": {"enabled": True, "token_path": str(connector_dir / "calendar_token.json")},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"AUTOBOT_SETUP_CONFIG_PATH": str(setup_path)}, clear=False):
                get_setup_config.cache_clear()
                manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)

                payload = manager.start_oauth("google_drive")

            authorization_url = payload["authorization_url"]
            self.assertIn("include_granted_scopes=true", authorization_url)
            self.assertIn("https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fdrive", authorization_url)
            self.assertIn("https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fgmail.modify", authorization_url)
            self.assertIn("https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fcalendar.readonly", authorization_url)
            oauth_payload = json.loads((connector_dir / "oauth_sessions.json").read_text(encoding="utf-8"))
            requested_connectors = oauth_payload["items"][payload["state"]]["requested_connectors"]
            self.assertEqual(requested_connectors, ["google_drive", "gmail", "google_calendar"])
        finally:
            get_setup_config.cache_clear()
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_exchange_oauth_code_writes_token_and_clears_session(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            (connector_dir / "client_secret.json").write_text(
                '{"installed": {"client_id": "abc", "client_secret": "def", "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost:8765/callback"]}}',
                encoding="utf-8",
            )

            start_payload = manager.start_oauth("google_drive")

            captured: list[object] = []

            def fake_urlopen(request, timeout=0):
                del timeout
                captured.append(request)
                return _FakeResponse(
                    '{"access_token": "drive-token", "refresh_token": "refresh-token", "token_type": "Bearer", "expires_in": 3600, "scope": "https://www.googleapis.com/auth/drive"}'
                )

            with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                payload = manager.exchange_oauth_code(
                    "google_drive",
                    code="auth-code",
                    state=start_payload["state"],
                )

            self.assertEqual(payload["status"], "authorized")
            request = captured[0]
            body = request.data.decode("utf-8")
            self.assertIn("grant_type=authorization_code", body)
            self.assertIn("code=auth-code", body)
            self.assertIn("code_verifier=", body)
            token_payload = json.loads((connector_dir / "drive_token.json").read_text(encoding="utf-8"))
            self.assertEqual(token_payload["access_token"], "drive-token")
            self.assertEqual(token_payload["refresh_token"], "refresh-token")
            oauth_payload = json.loads((connector_dir / "oauth_sessions.json").read_text(encoding="utf-8"))
            self.assertEqual(oauth_payload["items"], {})
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_exchange_oauth_code_writes_shared_token_to_all_requested_connectors(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"google_workspace_{uuid.uuid4().hex}"
        try:
            connector_dir = state_dir / "connectors" / "google_workspace"
            connector_dir.mkdir(parents=True, exist_ok=True)
            client_secret_path = connector_dir / "client_secret.json"
            client_secret_path.write_text(
                '{"installed": {"client_id": "abc", "client_secret": "def", "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost:8765/callback"]}}',
                encoding="utf-8",
            )
            setup_path = state_dir / "javis_setup.json"
            setup_path.write_text(
                json.dumps(
                    {
                        "office": {
                            "google_workspace": {
                                "client_secret_path": str(client_secret_path),
                                "google_drive": {"enabled": True, "token_path": str(connector_dir / "drive_token.json")},
                                "gmail": {"enabled": True, "token_path": str(connector_dir / "gmail_token.json")},
                                "google_calendar": {"enabled": True, "token_path": str(connector_dir / "calendar_token.json")},
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            with patch.dict("os.environ", {"AUTOBOT_SETUP_CONFIG_PATH": str(setup_path)}, clear=False):
                get_setup_config.cache_clear()
                manager = GoogleWorkspaceConnectorManager(state_dir=state_dir)
                start_payload = manager.start_oauth("google_drive")

                def fake_urlopen(request, timeout=0):
                    del timeout
                    return _FakeResponse(
                        '{"access_token": "shared-token", "refresh_token": "shared-refresh", "token_type": "Bearer", "expires_in": 3600, "scope": "https://www.googleapis.com/auth/drive https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/calendar.readonly"}'
                    )

                with patch("ecosystem.domains.connectors.google_workspace.urllib.request.urlopen", side_effect=fake_urlopen):
                    payload = manager.exchange_oauth_code(
                        "google_drive",
                        code="auth-code",
                        state=start_payload["state"],
                    )

            self.assertEqual(payload["status"], "authorized")
            self.assertEqual(len(payload["token_paths"]), 3)
            for filename in ("drive_token.json", "gmail_token.json", "calendar_token.json"):
                token_payload = json.loads((connector_dir / filename).read_text(encoding="utf-8"))
                self.assertEqual(token_payload["access_token"], "shared-token")
                self.assertEqual(token_payload["refresh_token"], "shared-refresh")
        finally:
            get_setup_config.cache_clear()
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
