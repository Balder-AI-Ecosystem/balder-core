from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.memory.session_store import BrowserSessionStore
from ecosystem.domains.desktop_control.browser_agent.schemas.page_state_schema import BrowserPageState


class BrowserAgentSessionStoreTests(unittest.TestCase):
    def test_update_page_and_failures(self) -> None:
        store = BrowserSessionStore()
        store.update_page(BrowserPageState(url="https://z", title="t"))
        self.assertIsNotNone(store.current_page)
        store.note_failure("timeout")
        self.assertEqual(store.recent_failures[-1], "timeout")


if __name__ == "__main__":
    unittest.main()
