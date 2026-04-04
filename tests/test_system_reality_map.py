import unittest

from ecosystem.memory.knowledge import KnowledgeBase


class SystemRealityMapTests(unittest.TestCase):
    def test_system_reality_map_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("what is where reads writes dependencies relationships runtime system map", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/system_reality_map.md", paths)

    def test_knowledge_merge_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("knowledge merge local first external brain score ties build_context status", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/knowledge_merge_layer.md", paths)

    def test_search_library_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("search library scaffold weights metadata tags source summary posix paths", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/search_library_and_scaffold.md", paths)

    def test_runtime_operational_flow_graph_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("runtime operational flow control flow cli api orchestrator intent llm events", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn(
            "external_brain:graph_system/architecture_graph/runtime_operational_flow.md",
            paths,
        )

    def test_runtime_data_and_control_relationships_are_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("what calls what reads writes config runtime logs events ollama", top_k=10)
        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn(
            "external_brain:graph_system/relationships/runtime_data_and_control_relationships.md",
            paths,
        )


if __name__ == "__main__":
    unittest.main()
