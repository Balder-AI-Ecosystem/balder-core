"""Ensure P2 domain modules match RepoGraphView default manifest factories (G8)."""

from __future__ import annotations

import unittest
from pathlib import Path

from ecosystem.intelligence.graph.repo_view import RepoGraphView

# Must stay in sync with RepoGraphView._default_manifest_providers P2 entries.
P2_MODULE_IDS = ("office_assistant", "channel_gateway", "connectors")


class P2RepoGraphManifestAlignmentTests(unittest.TestCase):
    def test_default_manifest_providers_for_p2_validate(self) -> None:
        root = Path(__file__).resolve().parents[1]
        view = RepoGraphView(root_dir=root)
        for module_id in P2_MODULE_IDS:
            with self.subTest(module_id=module_id):
                provider = view.manifest_providers.get(module_id)
                self.assertIsNotNone(provider, f"missing manifest provider for {module_id}")
                manifest = provider()
                issues = manifest.validate()
                self.assertEqual(issues, [], f"{module_id}: {issues}")


if __name__ == "__main__":
    unittest.main()
