import unittest

from ecosystem.cognition.intent import fallback_intent
from ecosystem.config.settings import get_settings


class SmokeTests(unittest.TestCase):
    def test_settings_bootstrap(self) -> None:
        settings = get_settings()
        self.assertTrue(settings.intent_model)
        self.assertTrue(settings.reasoning_model)
        self.assertTrue(settings.knowledge_dir.exists())
        self.assertTrue(settings.external_brain_dir.exists())

    def test_fallback_intent_for_architecture_prompt(self) -> None:
        decision = fallback_intent("design a clean architecture for the ecosystem")
        self.assertEqual(decision.mode, "plan")
        self.assertEqual(decision.answer_model, "reasoning")


if __name__ == "__main__":
    unittest.main()
