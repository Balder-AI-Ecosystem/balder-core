import json
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.memory.hybrid import HybridIndexManager
from ecosystem.memory.library import ExternalBrainLibrary


class HybridRetrievalTests(unittest.TestCase):
    def test_hybrid_index_supports_search_and_benchmark(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"hybrid_retrieval_{uuid.uuid4().hex}"
        external_root = root / "external"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        doc = external_root / "world" / "canonical" / "summaries" / "prompt_portability.md"
        doc.parent.mkdir(parents=True, exist_ok=True)
        doc.write_text(
            "\n".join(
                [
                    "# Prompt Portability",
                    "## Related Entities: portability, topology, retrieval",
                    "## Summary",
                    "Instruction portability and retrieval topology help agent systems stay grounded.",
                ]
            ),
            encoding="utf-8",
        )

        manager = HybridIndexManager(root=external_root)
        snapshot = manager.warm()
        self.assertTrue(Path(snapshot.manifest_path).exists())

        library = ExternalBrainLibrary(root=external_root)
        hits = library.search("portability topology retrieval", top_k=2, lane="world", use_hybrid=True)
        self.assertEqual(hits[0].path, "world/canonical/summaries/prompt_portability.md")

        benchmark = manager.benchmark(
            ["portability topology retrieval"],
            lane="world",
            state_dir=state_dir,
            outputs_dir=outputs_dir,
        )
        self.assertTrue(Path(benchmark["state_path"]).exists())
        self.assertTrue(Path(benchmark["report_path"]).exists())
        payload = json.loads(Path(benchmark["state_path"]).read_text(encoding="utf-8"))
        self.assertEqual(payload["query_count"], 1)


if __name__ == "__main__":
    unittest.main()
