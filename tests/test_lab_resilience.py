import unittest
import uuid

from ecosystem.cognition.intent import fallback_intent
from ecosystem.config.settings import get_settings
from ecosystem.execution.sandbox import SandboxRunner
from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.memory.strategy import StrategyMemory
from ecosystem.seaf.types import coerce_bool, coerce_float, coerce_list_of_str, coerce_verdict


class LabResilienceTests(unittest.TestCase):
    def test_fallback_intent_recognizes_vietnamese_self_upgrade_prompt(self) -> None:
        decision = fallback_intent("ban hay tu nang cap ban than va tu toi uu tiep")
        self.assertEqual(decision.mode, "research")
        self.assertEqual(decision.intent, "internal_evolution")
        self.assertEqual(decision.answer_model, "reasoning")

    def test_coercion_helpers_handle_llm_friendly_values(self) -> None:
        self.assertEqual(coerce_float("High", 0.5), 0.8)
        self.assertEqual(coerce_float("75%", 0.5), 0.75)
        self.assertTrue(coerce_bool("approved"))
        self.assertEqual(coerce_verdict("success"), "improved")
        self.assertEqual(coerce_list_of_str("cpu, memory\nlatency"), ["cpu", "memory", "latency"])

    def test_strategy_memory_persists_updates_for_existing_pattern(self) -> None:
        settings = get_settings()
        path = settings.tmp_dir / f"strategy_{uuid.uuid4().hex}.json"
        memory = StrategyMemory(path)
        memory.learn_from_result("hypothesis-a", False, "first")
        memory.learn_from_result("hypothesis-a", True, "second")

        reloaded = StrategyMemory(path)
        self.assertEqual(reloaded.patterns["patterns"][0]["count"], 2)
        self.assertEqual(reloaded.patterns["patterns"][0]["success"], 1)
        self.assertEqual(reloaded.patterns["patterns"][0]["last_reason"], "second")

    def test_knowledge_conflict_score_is_normalized(self) -> None:
        settings = get_settings()
        local_root = settings.tmp_dir / f"local_knowledge_{uuid.uuid4().hex}"
        external_root = settings.tmp_dir / f"external_knowledge_{uuid.uuid4().hex}"

        local_doc = local_root / "references" / "local.md"
        external_doc = external_root / "knowledge_base" / "summaries" / "external.md"
        local_doc.parent.mkdir(parents=True, exist_ok=True)
        external_doc.parent.mkdir(parents=True, exist_ok=True)

        local_doc.write_text("latency budget", encoding="utf-8")
        external_doc.write_text("latency budget throughput recovery planner sandbox", encoding="utf-8")

        kb = KnowledgeBase(root=local_root, external_root=external_root)
        kb.search("latency budget throughput recovery planner sandbox")

        self.assertGreaterEqual(kb.knowledge_conflict_score, 0.0)
        self.assertLessEqual(kb.knowledge_conflict_score, 1.0)


class SandboxSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_subprocess_lab_blocks_file_writes(self) -> None:
        settings = get_settings()
        runner = SandboxRunner()
        result = await runner.execute_code("open('danger.txt', 'w').write('x')", settings.tmp_dir)
        self.assertFalse(result["success"])
        self.assertIn("blocked", result["error"])


if __name__ == "__main__":
    unittest.main()
