import unittest

from ecosystem.memory.knowledge import KnowledgeBase


class CriticalComponentCoverageTests(unittest.TestCase):
    def test_orchestrator_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("orchestrator core flow system prompt emit_event knowledge base", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/orchestrator_core_flow.md", paths)

    def test_entrypoints_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("api cli entrypoints health chat knowledge search preflight warmup", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/entrypoints_and_interfaces.md", paths)

    def test_intent_and_model_roles_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("intent router refined_query answer_model reasoning fast model roles", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/intent_router_and_model_roles.md", paths)

    def test_settings_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("settings runtime directories ollama connect timeout warmup keep_alive", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/settings_runtime_state_and_model_policy.md", paths)

    def test_observability_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("observability events jsonl turn_completed logs", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/observability_and_event_log.md", paths)


if __name__ == "__main__":
    unittest.main()
