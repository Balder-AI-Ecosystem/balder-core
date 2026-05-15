import json
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.research import ResearchPulseManager
from ecosystem.self_upgrade.autonomy import AutonomousEvolutionManager


class WorldBrainPromotionTests(unittest.IsolatedAsyncioTestCase):
    async def test_research_pulse_promotes_signal_into_world_brain_layout(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"world_brain_promotion_{uuid.uuid4().hex}"
        external_root = root / "external"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile()
        pulse = ResearchPulseManager(
            external_brain_dir=external_root,
            state_dir=state_dir,
            outputs_dir=outputs_dir,
        )

        result = await pulse.run(
            ["AI retrieval"],
            profile,
            seed_papers=[
                {
                    "title": "Grounded retrieval planning for agent systems",
                    "summary": "This paper studies grounded retrieval planning, trust-aware RAG, and agent memory routing.",
                    "published": "2026-04-05T00:00:00Z",
                    "url": "https://example.invalid/grounded-retrieval",
                    "authors": ["A. Researcher"],
                }
            ],
        )

        self.assertTrue(Path(result.promotion_manifest_path).exists())
        self.assertTrue(Path(result.gap_backlog_path).exists())
        self.assertEqual(len(result.raw_signal_paths), 1)
        self.assertEqual(len(result.filtered_record_paths), 1)
        self.assertEqual(len(result.canonical_record_paths), 1)
        canonical_text = Path(result.canonical_record_paths[0]).read_text(encoding="utf-8")
        self.assertIn("## Claims", canonical_text)
        self.assertIn("## Related Entities", canonical_text)
        self.assertIn("trust-aware RAG", canonical_text)

    async def test_research_pulse_records_gap_for_capacity_deferred_signal(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"world_brain_gap_{uuid.uuid4().hex}"
        external_root = root / "external"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile()
        pulse = ResearchPulseManager(
            external_brain_dir=external_root,
            state_dir=state_dir,
            outputs_dir=outputs_dir,
        )

        result = await pulse.run(
            ["AI"],
            profile,
            seed_papers=[
                {
                    "title": "70B multimodal retrieval planner for agent systems",
                    "summary": "A multimodal retrieval planner for agent systems that needs 70B reasoning, video understanding, and 1M context windows.",
                    "published": "2026-04-05T00:00:00Z",
                    "url": "https://example.invalid/multimodal-planner",
                    "authors": ["B. Researcher"],
                }
            ],
        )

        with open(result.gap_backlog_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)

        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["recommended_action"], "defer_capacity")


if __name__ == "__main__":
    unittest.main()
