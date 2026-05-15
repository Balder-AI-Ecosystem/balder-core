from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.planning.verifier import VerificationSpec, verify_postconditions


class BrowserAgentVerifierTests(unittest.TestCase):
    def test_verify_postconditions_passes(self) -> None:
        ok, msg = verify_postconditions(
            [VerificationSpec("url", "https://x.test")],
            readers={"url": lambda: "https://x.test"},
        )
        self.assertTrue(ok)
        self.assertEqual(msg, "ok")

    def test_verify_postconditions_fails_on_mismatch(self) -> None:
        ok, msg = verify_postconditions(
            [VerificationSpec("url", "https://a")],
            readers={"url": lambda: "https://b"},
        )
        self.assertFalse(ok)
        self.assertIn("mismatch", msg)


if __name__ == "__main__":
    unittest.main()
