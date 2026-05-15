from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.memory.route_cache import RouteCache


class BrowserAgentRouteCacheTests(unittest.TestCase):
    def test_boost_for_known_url(self) -> None:
        cache = RouteCache()
        cache.remember("https://billing.example", "download_invoice")
        self.assertGreater(cache.boost_for_url("https://billing.example"), 0)


if __name__ == "__main__":
    unittest.main()
