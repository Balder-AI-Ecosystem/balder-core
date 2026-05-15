from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.resolvers.candidate_ranker import rank_candidates
from ecosystem.domains.desktop_control.browser_agent.resolvers.locator_builder import build_locator_candidates


class BrowserAgentCandidateRankerTests(unittest.TestCase):
    def test_semantic_query_boosts_match(self) -> None:
        cands = build_locator_candidates(role="button", name="Continue anyway", text="Continue")
        ranked = rank_candidates(cands, semantic_query="continue")
        self.assertGreater(len(ranked), 0)
        self.assertGreater(ranked[0].score, 0)


if __name__ == "__main__":
    unittest.main()
