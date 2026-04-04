import unittest

from ecosystem.runtime.orchestrator import _build_system_prompt


class OrchestratorPromptTests(unittest.TestCase):
    def test_system_prompt_contains_local_first_rules(self) -> None:
        prompt = _build_system_prompt("plan", "sample context")

        self.assertIn("runtime/data/knowledge as the primary working knowledge root", prompt)
        self.assertIn("runtime/data/external_brain as supplementary knowledge and long-term memory", prompt)
        self.assertIn("runtime/data/external_brain/graph_system as the relationship and topology map", prompt)
        self.assertIn("prefer local knowledge for runtime and project-specific decisions", prompt)
        self.assertIn("[KNOWLEDGE_CONTEXT]", prompt)


if __name__ == "__main__":
    unittest.main()
