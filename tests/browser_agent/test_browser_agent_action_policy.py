from __future__ import annotations

import unittest

from pydantic import ValidationError

from ecosystem.domains.desktop_control.browser_agent.safety.action_policy import (
    BrowserActionRequestPolicy,
    evaluate_browser_action_policy,
)
from ecosystem.domains.desktop_control.browser_agent.safety.sensitive_data import (
    redact_sensitive_data,
    strip_sensitive_text,
)


class BrowserAgentActionPolicyTests(unittest.TestCase):
    def test_policy_blocks_disallowed_domain(self) -> None:
        decision = evaluate_browser_action_policy(
            BrowserActionRequestPolicy(
                action="navigate",
                target_url="https://evil.example.org",
                allowed_domains=["example.com"],
            )
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "domain_policy_block")

    def test_policy_rejects_unsafe_wildcard_domain(self) -> None:
        with self.assertRaises(ValidationError):
            evaluate_browser_action_policy(
                BrowserActionRequestPolicy(
                    action="navigate",
                    target_url="https://example.com",
                    allowed_domains=["*.com"],
                )
            )

    def test_policy_requires_confirmation_for_side_effect_action(self) -> None:
        decision = evaluate_browser_action_policy(
            BrowserActionRequestPolicy(
                action="click",
                target_url="https://example.com",
                allowed_domains=["example.com"],
                parameters={"target": "Buy now"},
            )
        )
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_confirmation)
        self.assertEqual(decision.reason, "confirmation_required")

    def test_policy_allows_confirmed_side_effect_action(self) -> None:
        decision = evaluate_browser_action_policy(
            BrowserActionRequestPolicy(
                action="click",
                target_url="https://example.com",
                allowed_domains=["example.com"],
                parameters={"target": "Next"},
                user_confirmed=True,
            )
        )
        self.assertTrue(decision.allowed)
        self.assertTrue(decision.requires_confirmation)

    def test_policy_redacts_sensitive_input_parameters(self) -> None:
        decision = evaluate_browser_action_policy(
            BrowserActionRequestPolicy(
                action="input",
                target_url="https://example.com",
                allowed_domains=["example.com"],
                parameters={"password": "secret", "text": "visible"},
                user_confirmed=True,
            )
        )
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.sanitized_parameters["password"], "[REDACTED]")
        self.assertEqual(decision.sanitized_parameters["text"], "visible")

    def test_redact_sensitive_data_nested_payload(self) -> None:
        payload = {"outer": {"api_key": "k", "note": "ok"}, "items": [{"token": "t"}]}
        out = redact_sensitive_data(payload)
        self.assertEqual(out["outer"]["api_key"], "[REDACTED]")
        self.assertEqual(out["outer"]["note"], "ok")
        self.assertEqual(out["items"][0]["token"], "[REDACTED]")

    def test_strip_sensitive_text_replaces_known_values(self) -> None:
        out = strip_sensitive_text("token abc123 should disappear", sensitive_values=["abc123"])
        self.assertEqual(out, "token [REDACTED] should disappear")


if __name__ == "__main__":
    unittest.main()
