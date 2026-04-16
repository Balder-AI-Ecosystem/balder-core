import json
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.self_upgrade.autonomy import AutonomousEvolutionManager
from ecosystem.research import ResearchPulseManager


class ResearchPulseTests(unittest.IsolatedAsyncioTestCase):
    async def test_research_pulse_queues_prompt_portability_signal(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile()
        pulse = self._make_pulse()
        result = await pulse.run(
            ["AI"],
            profile,
            seed_papers=[
                {
                    "title": "Prompt portability for agent systems",
                    "summary": "We study prompt portability, instruction design, and encoding robustness for LLM agents.",
                    "published": "2026-04-05T00:00:00Z",
                    "url": "https://example.invalid/prompt-portability",
                    "authors": ["A. Researcher"],
                }
            ],
        )
        self.assertEqual(result.actionable_count, 1)
        self.assertEqual(result.opportunities[0].mapped_scenario_id, "readable_language_hint_prompt")
        self.assertTrue(Path(result.source_registry_path).exists())
        self.assertTrue(Path(result.source_coverage_path).exists())
        self.assertTrue(Path(result.source_health_path).exists())
        self.assertTrue(Path(result.rejected_signals_path).exists())

    async def test_research_pulse_defers_capacity_heavy_signal(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile()
        pulse = self._make_pulse()
        result = await pulse.run(
            ["AI"],
            profile,
            seed_papers=[
                {
                    "title": "70B multimodal agent with 1M context",
                    "summary": "A multimodal video agent requiring 70B scale reasoning and 1M context windows.",
                    "published": "2026-04-05T00:00:00Z",
                    "url": "https://example.invalid/large-agent",
                    "authors": ["B. Researcher"],
                }
            ],
        )
        self.assertEqual(result.deferred_count, 1)
        self.assertEqual(result.opportunities[0].action, "defer_capacity")
        with open(result.queue_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["items"][0]["ceiling_status"], "deferred_capacity")
        with open(result.source_coverage_path, "r", encoding="utf-8") as handle:
            coverage = json.load(handle)
        self.assertEqual(len(coverage["items"]), 1)

    async def test_research_pulse_rejects_low_signal_noise(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile()
        pulse = self._make_pulse()
        result = await pulse.run(
            ["AI"],
            profile,
            seed_papers=[
                {
                    "title": "Community roundup webinar",
                    "summary": "A marketing event and celebration with no technical depth.",
                    "published": "2026-04-05T00:00:00Z",
                    "url": "https://huggingface.co/blog/community-roundup",
                    "authors": ["C. Writer"],
                }
            ],
        )

        self.assertEqual(result.fetched_count, 1)
        self.assertEqual(len(result.opportunities), 0)
        with open(result.rejected_signals_path, "r", encoding="utf-8") as handle:
            rejected = json.load(handle)
        self.assertEqual(len(rejected["items"]), 1)
        self.assertEqual(rejected["items"][0]["verification"]["status"], "TRASH")

    def _make_pulse(self) -> ResearchPulseManager:
        settings = get_settings()
        root = settings.tmp_dir / f"research_pulse_test_{uuid.uuid4().hex}"
        external_root = root / "external"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        return ResearchPulseManager(
            external_brain_dir=external_root,
            state_dir=state_dir,
            outputs_dir=outputs_dir,
        )


if __name__ == "__main__":
    unittest.main()
