import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config.settings import get_settings
from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.memory.library import ExternalBrainLibrary


class ExternalBrainCompatibilityTests(unittest.TestCase):
    def _make_root(self, prefix: str) -> Path:
        settings = get_settings()
        root = settings.tmp_dir / f"{prefix}_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def test_search_reads_legacy_and_logical_world_layouts(self) -> None:
        root = self._make_root("external_brain_router_test")
        try:
            library = ExternalBrainLibrary(root=root)

            legacy_doc = root / "knowledge_base" / "summaries" / "legacy_rag.md"
            logical_doc = root / "world" / "canonical" / "summaries" / "logical_rag.md"
            logical_doc.parent.mkdir(parents=True, exist_ok=True)

            legacy_doc.write_text(
                "# Legacy RAG\n## Summary\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )
            logical_doc.write_text(
                "# Logical RAG\n## Summary\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )

            hits = library.search("grounded retrieval agent systems", top_k=4)
            paths = {hit.path for hit in hits}
            self.assertIn("knowledge_base/summaries/legacy_rag.md", paths)
            self.assertIn("world/canonical/summaries/logical_rag.md", paths)
            for hit in hits:
                if hit.path in paths:
                    self.assertEqual(hit.lane, "world")
                    self.assertEqual(hit.canonical_zone, "world.canonical.summaries")
        finally:
            shutil.rmtree(root, ignore_errors=True)


class KnowledgeRouterTests(unittest.TestCase):
    def _make_root(self, prefix: str) -> Path:
        settings = get_settings()
        root = settings.tmp_dir / f"{prefix}_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def test_self_query_prefers_local_then_self_lane(self) -> None:
        local_root = self._make_root("local_router_test")
        external_root = self._make_root("external_router_test")
        try:
            kb = KnowledgeBase(root=local_root, external_root=external_root)

            (local_root / "references" / "runtime_watchdog.md").write_text(
                "# Runtime Watchdog\n## Summary\nJarvis runtime watchdog architecture and restart policy.",
                encoding="utf-8",
            )
            (external_root / "graph_system" / "architecture_graph" / "runtime_watchdog.md").write_text(
                "# Runtime Watchdog Graph\n## Summary\nJarvis runtime watchdog architecture and dependency map.",
                encoding="utf-8",
            )
            (external_root / "knowledge_base" / "summaries" / "watchdog_generic.md").write_text(
                "# Watchdog Summary\n## Summary\nA watchdog monitors long running services.",
                encoding="utf-8",
            )

            hits = kb.search("kien truc runtime watchdog cua jarvis", top_k=4)

            self.assertEqual(kb.last_query_plan["primary_lane"], "self")
            self.assertEqual(hits[0].source, "local")
            external_lanes = [hit.lane for hit in hits if hit.source == "external_brain"]
            self.assertTrue(external_lanes)
            self.assertEqual(external_lanes[0], "self")
        finally:
            shutil.rmtree(local_root, ignore_errors=True)
            shutil.rmtree(external_root, ignore_errors=True)

    def test_procedural_query_prefers_procedural_lane(self) -> None:
        local_root = self._make_root("local_router_test")
        external_root = self._make_root("external_router_test")
        try:
            kb = KnowledgeBase(root=local_root, external_root=external_root)

            (external_root / "skills_library" / "workflows" / "retrieval_workflow.md").write_text(
                "# Retrieval Workflow\n## Summary\nHow to run the retrieval workflow for agent systems.",
                encoding="utf-8",
            )
            (external_root / "graph_system" / "architecture_graph" / "retrieval_flow.md").write_text(
                "# Retrieval Flow\n## Summary\nRuntime topology for the retrieval stack.",
                encoding="utf-8",
            )

            hits = kb.search("lam sao chay retrieval workflow", top_k=4)

            self.assertEqual(kb.last_query_plan["primary_lane"], "procedural")
            external_lanes = [hit.lane for hit in hits if hit.source == "external_brain"]
            self.assertTrue(external_lanes)
            self.assertEqual(external_lanes[0], "procedural")
        finally:
            shutil.rmtree(local_root, ignore_errors=True)
            shutil.rmtree(external_root, ignore_errors=True)

    def test_compute_profile_reduces_context_budget(self) -> None:
        local_root = self._make_root("local_router_test")
        external_root = self._make_root("external_router_test")
        try:
            kb = KnowledgeBase(root=local_root, external_root=external_root)

            (local_root / "references" / "rag_reference.md").write_text(
                "# RAG Reference\n## Summary\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )
            for index in range(4):
                (external_root / "knowledge_base" / "summaries" / f"rag_{index}.md").write_text(
                    f"# RAG {index}\n## Summary\nGrounded retrieval for agent systems number {index}.",
                    encoding="utf-8",
                )

            degraded_hits = kb.search(
                "grounded retrieval agent systems",
                profile_id="degraded_local",
            )
            degraded_plan = dict(kb.last_query_plan)
            deep_hits = kb.search(
                "grounded retrieval agent systems",
                profile_id="hybrid_deep",
            )

            self.assertEqual(degraded_plan["budget"]["profile_id"], "degraded_local")
            self.assertLessEqual(len(degraded_hits), 2)
            self.assertGreaterEqual(len(deep_hits), 4)
            self.assertEqual(kb.last_query_plan["budget"]["profile_id"], "hybrid_deep")
        finally:
            shutil.rmtree(local_root, ignore_errors=True)
            shutil.rmtree(external_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
