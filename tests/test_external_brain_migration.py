import json
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.memory.migration import ExternalBrainMigrationManager


class ExternalBrainMigrationTests(unittest.TestCase):
    def test_migration_copies_legacy_layout_into_logical_lanes_and_writes_manifests(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"external_brain_migration_{uuid.uuid4().hex}"
        external_root = root / "external"
        state_dir = root / "state"
        (external_root / "knowledge_base" / "summaries").mkdir(parents=True, exist_ok=True)
        (external_root / "skills_library" / "workflows").mkdir(parents=True, exist_ok=True)
        (external_root / "graph_system" / "architecture_graph").mkdir(parents=True, exist_ok=True)
        (external_root / "memory" / "episodic_memory").mkdir(parents=True, exist_ok=True)

        (external_root / "knowledge_base" / "summaries" / "rag.md").write_text(
            "# RAG\n## Summary\nGrounded retrieval for agents.",
            encoding="utf-8",
        )
        (external_root / "skills_library" / "workflows" / "release.md").write_text(
            "# Release Workflow\n## Summary\nHow to ship the runtime.",
            encoding="utf-8",
        )
        (external_root / "graph_system" / "architecture_graph" / "runtime.md").write_text(
            "# Runtime Graph\n## Summary\nJarvis runtime topology.",
            encoding="utf-8",
        )
        (external_root / "memory" / "episodic_memory" / "user_note.md").write_text(
            "# User Note\n## Summary\nProject Phoenix is important.",
            encoding="utf-8",
        )

        result = ExternalBrainMigrationManager(external_brain_dir=external_root, state_dir=state_dir).migrate()

        self.assertTrue(Path(result.manifest_path).exists())
        self.assertTrue(Path(result.archive_manifest_path).exists())
        self.assertTrue((external_root / "world" / "canonical" / "summaries" / "rag.md").exists())
        self.assertTrue((external_root / "procedural" / "workflows" / "release.md").exists())
        self.assertTrue((external_root / "self" / "system_map" / "architecture" / "runtime.md").exists())
        self.assertTrue((external_root / "user" / "episodic_notes" / "user_note.md").exists())

        archive = json.loads(Path(result.archive_manifest_path).read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(archive["items"]), 4)


if __name__ == "__main__":
    unittest.main()
