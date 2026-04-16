import uuid
import unittest
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.graph.repo_view import FlowSpec, ModuleSpec, RepoGraphView


def _workspace_tmp_dir(name: str) -> Path:
    root = Path(get_settings().tmp_dir) / f"{name}_{uuid.uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    return root


class RepoGraphViewTests(unittest.TestCase):
    def test_build_payload_tracks_flow_membership_and_file_counts(self) -> None:
        root = _workspace_tmp_dir("repo_graph_view")
        (root / "src" / "alpha").mkdir(parents=True, exist_ok=True)
        (root / "src" / "beta").mkdir(parents=True, exist_ok=True)
        (root / "src" / "alpha" / "main.py").write_text("print('alpha')\n", encoding="utf-8")
        (root / "src" / "alpha" / "notes.md").write_text("# alpha\n", encoding="utf-8")
        (root / "src" / "beta" / "runner.py").write_text("print('beta')\n", encoding="utf-8")

        module_specs = (
            ModuleSpec(
                module_id="alpha",
                label="Alpha",
                category="core",
                status="active",
                description="Alpha module",
                paths=("src/alpha",),
                capability_seed=("alpha.plan", "alpha.run"),
            ),
            ModuleSpec(
                module_id="beta",
                label="Beta",
                category="support",
                status="planned",
                description="Beta module",
                paths=("src/beta",),
                capability_seed=("beta.read",),
            ),
        )
        flow_specs = (
            FlowSpec(
                flow_id="alpha_loop",
                label="Alpha Loop",
                status="active",
                description="Alpha to Beta flow",
                module_ids=("alpha", "beta"),
            ),
        )
        view = RepoGraphView(
            root_dir=root,
            module_specs=module_specs,
            flow_specs=flow_specs,
            manifest_providers={},
        )

        payload = view.build_payload()
        nodes_by_id = {item["id"]: item for item in payload["nodes"]}
        edges_by_id = {item["id"]: item for item in payload["edges"]}

        self.assertEqual(payload["summary"]["flow_count"], 1)
        self.assertEqual(payload["summary"]["module_count"], 2)
        self.assertEqual(payload["default_focus_flow_id"], "alpha_loop")
        self.assertEqual(nodes_by_id["module:alpha"]["file_count"], 2)
        self.assertEqual(nodes_by_id["module:beta"]["file_count"], 1)
        self.assertEqual(nodes_by_id["module:alpha"]["flow_ids"], ["alpha_loop"])
        self.assertEqual(nodes_by_id["module:beta"]["flow_ids"], ["alpha_loop"])
        self.assertIn("capability:alpha:alpha-plan", nodes_by_id)
        self.assertIn("capability:beta:beta-read", nodes_by_id)
        self.assertIn("flow:alpha_loop|module:alpha|flow", edges_by_id)
        self.assertIn("module:alpha|module:beta|sequence", edges_by_id)


if __name__ == "__main__":
    unittest.main()
