import unittest

from ecosystem.memory.knowledge import KnowledgeBase


class CoreRuntimeKnowledgeTests(unittest.TestCase):
    def test_core_runtime_reference_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("orchestrator intent memory llm execution safety runner", top_k=10)

        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn("local:references/core_runtime_system.md", paths)

    def test_core_graph_runtime_topology_is_retrievable(self) -> None:
        kb = KnowledgeBase()
        hits = kb.search("topology dependency orchestrator cli api graph system", top_k=10)

        paths = {f"{hit.source}:{hit.path}" for hit in hits}
        self.assertIn(
            "external_brain:graph_system/architecture_graph/core_runtime_topology.md",
            paths,
        )


if __name__ == "__main__":
    unittest.main()
