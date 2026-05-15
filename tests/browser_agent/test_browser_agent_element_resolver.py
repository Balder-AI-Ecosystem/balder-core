from __future__ import annotations

import unittest

from ecosystem.domains.desktop_control.browser_agent.resolvers.candidate_ranker import RankedCandidate, rank_candidates
from ecosystem.domains.desktop_control.browser_agent.resolvers.element_resolver import resolve_element
from ecosystem.domains.desktop_control.browser_agent.resolvers.locator_builder import LocatorCandidate, build_locator_candidates


class BrowserAgentElementResolverTests(unittest.TestCase):
    def test_ambiguous_when_top_scores_tied(self) -> None:
        ranked = [
            RankedCandidate(LocatorCandidate("text", "Continue"), 5.0),
            RankedCandidate(LocatorCandidate("text", "Continue"), 5.0),
        ]
        result = resolve_element(ranked, score_epsilon=0.25)
        self.assertTrue(result.ambiguous)

    def test_unique_top_resolves(self) -> None:
        cands = build_locator_candidates(role="button", name="UniqueXYZ", testid="u1")
        ranked = rank_candidates(cands, semantic_query="UniqueXYZ")
        result = resolve_element(ranked, score_epsilon=0.01)
        self.assertFalse(result.ambiguous)
        self.assertIsNotNone(result.chosen)


if __name__ == "__main__":
    unittest.main()
