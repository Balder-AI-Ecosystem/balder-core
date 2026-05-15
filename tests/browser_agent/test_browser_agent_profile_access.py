from __future__ import annotations

import unittest
import uuid
import shutil
from unittest.mock import MagicMock

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control.browser_agent.execution.playwright_adapter import (
    PlaywrightExecutionAdapter,
)
from ecosystem.domains.desktop_control.browser_agent.safety.profile_access import (
    evaluate_profile_access,
    profile_uses_authenticated_state,
    sanitize_profile_for_audit,
)
from ecosystem.domains.desktop_control.browser_agent.schemas.session_schema import BrowserProfileSettings


class BrowserAgentProfileAccessTests(unittest.TestCase):
    def test_profile_without_auth_state_does_not_require_confirmation(self) -> None:
        profile = BrowserProfileSettings()
        self.assertFalse(profile_uses_authenticated_state(profile))
        decision = evaluate_profile_access(profile, user_confirmed=False)
        self.assertTrue(decision.allowed)
        self.assertFalse(decision.requires_confirmation)

    def test_profile_with_user_data_dir_requires_confirmation(self) -> None:
        profile = BrowserProfileSettings(user_data_dir="C:\\Users\\Admin\\ChromeProfile")
        self.assertTrue(profile_uses_authenticated_state(profile))
        decision = evaluate_profile_access(profile, user_confirmed=False)
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_confirmation)
        self.assertEqual(decision.reason, "profile_confirmation_required")
        self.assertTrue(decision.sanitized_profile["user_data_dir"]["redacted"])

    def test_sanitize_profile_redacts_paths_and_proxy(self) -> None:
        profile = BrowserProfileSettings(
            user_data_dir="C:\\secret\\profile",
            storage_state="D:\\secret\\state.json",
            proxy="http://user:pass@example.com",
        )
        sanitized = sanitize_profile_for_audit(profile)
        self.assertTrue(sanitized["user_data_dir"]["redacted"])
        self.assertEqual(sanitized["storage_state"]["basename"], "state.json")
        self.assertTrue(sanitized["proxy"]["redacted"])

    def test_confirmed_profile_access_writes_audit_record(self) -> None:
        settings = get_settings()
        audit_dir = settings.tmp_dir / f"browser_profile_audit_{uuid.uuid4().hex}"
        before = set(audit_dir.glob("browser-profile-*.json")) if audit_dir.exists() else set()
        profile = BrowserProfileSettings(storage_state="D:\\Autobot\\state.json")

        try:
            decision = evaluate_profile_access(
                profile,
                user_confirmed=True,
                workflow="test_browser_profile",
                audit_records_dir=audit_dir,
            )

            self.assertTrue(decision.allowed)
            self.assertTrue(decision.audit_record_path)
            self.assertTrue(decision.audit_record_path.endswith(".json"))
            created = set(audit_dir.glob("browser-profile-*.json")) - before
            self.assertTrue(created)
        finally:
            shutil.rmtree(audit_dir, ignore_errors=True)

    def test_playwright_adapter_blocks_unconfirmed_authenticated_profile(self) -> None:
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(
            page_factory=lambda: page,
            profile=BrowserProfileSettings(user_data_dir="C:\\Users\\Admin\\ChromeProfile"),
        )

        result = adapter.start()

        self.assertEqual(result["status"], "awaiting_confirmation")
        self.assertFalse(adapter.started)
        page.goto.assert_not_called()

    def test_playwright_adapter_starts_confirmed_authenticated_profile(self) -> None:
        state_dir = get_settings().tmp_dir / f"browser_profile_audit_{uuid.uuid4().hex}"
        marker = uuid.uuid4().hex
        page = MagicMock()
        adapter = PlaywrightExecutionAdapter(
            page_factory=lambda: page,
            profile=BrowserProfileSettings(storage_state=f"D:\\Autobot\\{marker}.json"),
            profile_audit_records_dir=state_dir,
        )

        try:
            result = adapter.start(profile_access_confirmed=True)

            self.assertEqual(result["status"], "completed")
            self.assertTrue(adapter.started)
            self.assertTrue(result["evidence"]["profile_audit_path"])
            self.assertTrue(state_dir.exists())
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
