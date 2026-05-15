"""Ensure P3 LAB / evolution modules match RepoGraphView default manifest factories (G9)."""

from __future__ import annotations

import unittest
from pathlib import Path

from ecosystem.intelligence.graph.repo_view import RepoGraphView

# Must stay in sync with RepoGraphView._default_manifest_providers P3-oriented entries.
P3_MODULE_IDS = ("execution_lab", "research_self_evolution")


class P3RepoGraphManifestAlignmentTests(unittest.TestCase):
    def test_default_manifest_providers_for_p3_validate(self) -> None:
        root = Path(__file__).resolve().parents[1]
        view = RepoGraphView(root_dir=root)
        for module_id in P3_MODULE_IDS:
            with self.subTest(module_id=module_id):
                provider = view.manifest_providers.get(module_id)
                self.assertIsNotNone(provider, f"missing manifest provider for {module_id}")
                manifest = provider()
                issues = manifest.validate()
                self.assertEqual(issues, [], f"{module_id}: {issues}")


if __name__ == "__main__":
    unittest.main()
