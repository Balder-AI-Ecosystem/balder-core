from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.execution.cdp_adapter import CdpExecutionAdapter


class BrowserAgentCdpAdapterTests(unittest.TestCase):
    def test_unbound_evaluate_returns_failed(self) -> None:
        adapter = CdpExecutionAdapter()
        out = adapter.evaluate_js("1+1")
        self.assertEqual(out["status"], "failed")

    def test_bound_evaluate_invokes_fn(self) -> None:
        adapter = CdpExecutionAdapter(lambda expr, url: {"result": expr, "url": url})
        out = adapter.evaluate_js("ok", target_url="https://x")
        self.assertEqual(out["result"], "ok")
        self.assertEqual(out["url"], "https://x")


if __name__ == "__main__":
    unittest.main()
