from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.sensors.page_classifier import classify_page


class BrowserAgentPageClassifierTests(unittest.TestCase):
    def test_login_detection(self) -> None:
        self.assertEqual(classify_page(url="https://app.example/login", title="x"), "login")

    def test_form_detection(self) -> None:
        self.assertEqual(classify_page(url="https://app.example/register", title="x"), "form")


if __name__ == "__main__":
    unittest.main()
