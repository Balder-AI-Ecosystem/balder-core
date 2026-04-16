import unittest

from ecosystem.research.triage import SignalTriageAgent


class ResearchTriageTests(unittest.IsolatedAsyncioTestCase):
    async def test_triage_accepts_high_signal_spec(self) -> None:
        agent = SignalTriageAgent(None, {"fast": "stub", "signal_triager": "stub"})
        result = await agent.classify_batch(
            [
                {
                    "title": "Agent protocol update",
                    "summary": "A protocol specification for tool interoperability and agent routing.",
                    "source_type": "spec",
                    "requires_triage": False,
                }
            ]
        )

        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(result["accepted"][0]["verification"]["status"], "VERIFIED")

    async def test_triage_rejects_marketing_noise(self) -> None:
        agent = SignalTriageAgent(None, {"fast": "stub", "signal_triager": "stub"})
        result = await agent.classify_batch(
            [
                {
                    "title": "Podcast and celebration event",
                    "summary": "A community roundup and sponsor event without technical details.",
                    "source_type": "community_official",
                    "requires_triage": True,
                }
            ]
        )

        self.assertEqual(len(result["rejected"]), 1)
        self.assertEqual(result["rejected"][0]["verification"]["status"], "TRASH")


if __name__ == "__main__":
    unittest.main()
