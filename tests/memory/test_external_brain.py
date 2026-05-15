import unittest
import uuid
import shutil
from pathlib import Path

from ecosystem.config.settings import get_settings
from ecosystem.domains.memory import ExternalBrainLibrary


class ExternalBrainTests(unittest.TestCase):
    def _make_root(self) -> Path:
        settings = get_settings()
        root = settings.tmp_dir / f"external_brain_test_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def test_scaffold_is_created(self) -> None:
        root = self._make_root()
        try:
            library = ExternalBrainLibrary(root=root)
            self.assertTrue((root / "knowledge_base" / "summaries").exists())
            self.assertTrue((root / "skills_library" / "workflows").exists())
            self.assertTrue((root / "engineering" / "ai_ml" / "rag").exists())
            self.assertTrue((root / "graph_system" / "architecture_graph").exists())
            self.assertEqual(library.status()["documents"], 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_weighted_search_prefers_processed_knowledge(self) -> None:
        root = self._make_root()
        try:
            library = ExternalBrainLibrary(root=root)

            summary_doc = root / "knowledge_base" / "summaries" / "rag_summary.md"
            raw_doc = root / "raw_data" / "articles" / "rag_article.md"

            summary_doc.write_text(
                "# RAG Summary\n## Tags: [AI, RAG]\n## Summary\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )
            raw_doc.write_text(
                "# Raw RAG Article\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )

            hits = library.search("grounded retrieval agent systems")
            self.assertGreaterEqual(len(hits), 2)
            self.assertEqual(hits[0].zone, "knowledge_base.summaries")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
