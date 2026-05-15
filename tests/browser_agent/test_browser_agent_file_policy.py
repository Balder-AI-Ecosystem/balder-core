from __future__ import annotations

import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.domains.desktop_control.browser_agent.safety.file_policy import (
    BrowserFileAccessRequest,
    evaluate_browser_file_access,
    sanitize_path_for_evidence,
)


class BrowserAgentFilePolicyTests(unittest.TestCase):
    def make_workspace_dir(self, name: str) -> Path:
        root = Path("runtime") / "tmp" / "browser_file_policy_tests" / f"{name}-{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=False)
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        return root

    def test_upload_requires_confirmation_even_inside_allowed_root(self) -> None:
        root = self.make_workspace_dir("upload-confirmation")
        file_path = root / "report.pdf"
        file_path.write_text("ok", encoding="utf-8")

        decision = evaluate_browser_file_access(
            BrowserFileAccessRequest(
                operation="upload",
                path=str(file_path),
                allowed_roots=[root],
                allowed_extensions=[".pdf"],
            )
        )

        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_confirmation)
        self.assertEqual(decision.reason, "confirmation_required")
        self.assertNotIn(str(root), decision.sanitized_path)

    def test_confirmed_upload_allows_file_under_allowed_root(self) -> None:
        root = self.make_workspace_dir("confirmed-upload")
        file_path = root / "report.pdf"
        file_path.write_text("ok", encoding="utf-8")

        decision = evaluate_browser_file_access(
            BrowserFileAccessRequest(
                operation="upload",
                path=str(file_path),
                allowed_roots=[root],
                allowed_extensions=["pdf"],
                user_confirmed=True,
            )
        )

        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "allowed")
        self.assertEqual(decision.resolved_path, str(file_path.resolve()))

    def test_policy_blocks_file_outside_allowed_roots(self) -> None:
        allowed_root = self.make_workspace_dir("allowed-root")
        outside_root = self.make_workspace_dir("outside-root")
        file_path = outside_root / "report.pdf"
        file_path.write_text("ok", encoding="utf-8")

        decision = evaluate_browser_file_access(
            BrowserFileAccessRequest(
                operation="upload",
                path=str(file_path),
                allowed_roots=[allowed_root],
                user_confirmed=True,
            )
        )

        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "outside_allowed_roots")

    def test_policy_blocks_dangerous_extension(self) -> None:
        root = self.make_workspace_dir("dangerous-extension")
        file_path = root / "script.ps1"
        file_path.write_text("Write-Host nope", encoding="utf-8")

        decision = evaluate_browser_file_access(
            BrowserFileAccessRequest(
                operation="upload",
                path=str(file_path),
                allowed_roots=[root],
                user_confirmed=True,
            )
        )

        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "blocked_extension")

    def test_read_blocks_large_file_when_max_bytes_exceeded(self) -> None:
        root = self.make_workspace_dir("large-file")
        file_path = root / "large.txt"
        file_path.write_text("abcdef", encoding="utf-8")

        decision = evaluate_browser_file_access(
            BrowserFileAccessRequest(
                operation="read",
                path=str(file_path),
                allowed_roots=[root],
                max_bytes=3,
            )
        )

        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "file_too_large")

    def test_sanitized_path_keeps_basename_without_parent_directories(self) -> None:
        sanitized = sanitize_path_for_evidence(r"C:\Users\Admin\secret\invoice.pdf")
        self.assertIn("invoice.pdf", sanitized)
        self.assertNotIn("Users", sanitized)
        self.assertNotIn("secret", sanitized)


if __name__ == "__main__":
    unittest.main()
