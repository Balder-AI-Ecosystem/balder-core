import unittest
from types import SimpleNamespace

from ecosystem.memory.grounding import GroundingJudge


class AnswerGroundingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.judge = GroundingJudge()

    def test_known_fact_mode_for_verified_self_claim(self) -> None:
        payload = self.judge.assess([], primary_lane="self", self_query_claim="verified_from_code").to_dict()

        self.assertEqual(payload["mode"], "known_fact")
        self.assertGreaterEqual(payload["confidence"], 0.95)

    def test_retrieved_grounded_mode_for_verified_hits(self) -> None:
        hits = [
            SimpleNamespace(
                source="local",
                path="references/runtime_watchdog.md",
                score=4.2,
                metadata={"verification_status": "verified"},
            )
        ]

        payload = self.judge.assess(hits, primary_lane="self").to_dict()

        self.assertEqual(payload["mode"], "retrieved_grounded")
        self.assertFalse(payload["contradiction_detected"])

    def test_reasoned_inference_mode_for_graph_only_answer(self) -> None:
        payload = self.judge.assess([], primary_lane="self", graph_inference=True).to_dict()

        self.assertEqual(payload["mode"], "reasoned_inference")

    def test_insufficient_confidence_mode_for_conflicting_evidence(self) -> None:
        hits = [
            SimpleNamespace(
                source="local",
                path="references/runtime_watchdog.md",
                score=1.0,
                metadata={"verification_status": "verified"},
            ),
            SimpleNamespace(
                source="external_brain",
                path="world/canonical/summaries/watchdog.md",
                score=4.0,
                metadata={"verification_status": "verified"},
            ),
        ]

        payload = self.judge.assess(hits, primary_lane="self", conflict_score=0.7).to_dict()

        self.assertEqual(payload["mode"], "insufficient_confidence")
        self.assertTrue(payload["contradiction_detected"])


if __name__ == "__main__":
    unittest.main()
