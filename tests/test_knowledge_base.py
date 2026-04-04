import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config.settings import get_settings
from ecosystem.memory.knowledge import KnowledgeBase


class KnowledgeBaseTests(unittest.TestCase):
    def _make_root(self, prefix: str) -> Path:
        settings = get_settings()
        root = settings.tmp_dir / f"{prefix}_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def test_local_knowledge_is_separate_from_external_brain(self) -> None:
        settings = get_settings()
        self.assertNotEqual(settings.knowledge_dir, settings.external_brain_dir)

    def test_search_prefers_local_before_external_brain(self) -> None:
        local_root = self._make_root("local_knowledge_test")
        external_root = self._make_root("external_brain_test")
        try:
            kb = KnowledgeBase(root=local_root, external_root=external_root)

            local_doc = kb.local_library.root / "references" / "rag_reference.md"
            external_doc = kb.external_library.root / "raw_data" / "articles" / "rag_article.md"

            local_doc.write_text(
                "# RAG Reference\n## Tags: [agent, retrieval]\n## Summary\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )
            external_doc.write_text(
                "# RAG Article\nGrounded retrieval for agent systems.",
                encoding="utf-8",
            )

            hits = kb.search("grounded retrieval agent systems", top_k=4)
            self.assertGreaterEqual(len(hits), 2)
            self.assertEqual(hits[0].source, "local")

            context = kb.build_context("grounded retrieval agent systems", top_k=4)
            self.assertIn("[SOURCE] local:references/rag_reference.md", context)
            self.assertIn("[SOURCE] external_brain:raw_data/articles/rag_article.md", context)

            status = kb.status()
            self.assertEqual(status["roots"]["local"], str(kb.local_library.root))
            self.assertEqual(status["roots"]["external_brain"], str(kb.external_library.root))
        finally:
            shutil.rmtree(local_root, ignore_errors=True)
            shutil.rmtree(external_root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
