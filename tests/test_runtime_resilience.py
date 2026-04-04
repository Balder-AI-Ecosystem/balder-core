import unittest
from unittest.mock import patch

from ecosystem.cognition.intent import IntentDecision
from ecosystem.runtime.orchestrator import run_turn


class RuntimeResilienceTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_returns_clear_message_when_generation_fails(self) -> None:
        fallback_intent = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="hello",
            answer_model="fast",
            confidence=0.4,
        )

        with patch("ecosystem.runtime.orchestrator.analyze_intent", return_value=fallback_intent):
            with patch("ecosystem.runtime.orchestrator.LLMClient.generate", side_effect=RuntimeError("model down")):
                result = await run_turn("hello")

        self.assertIn("Local model request failed or is still loading", result["content"])


if __name__ == "__main__":
    unittest.main()
