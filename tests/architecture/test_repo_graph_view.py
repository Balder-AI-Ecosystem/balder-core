import uuid
import unittest
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.intelligence.graph import FlowSpec, ModuleSpec, RepoGraphView, ScopeResolver


def _workspace_tmp_dir(name: str) -> Path:
    root = Path(get_settings().tmp_dir) / f"{name}_{uuid.uuid4().hex}"
    root.mkdir(parents=True, exist_ok=True)
    return root


class RepoGraphViewTests(unittest.TestCase):
    def test_default_payload_covers_repo_kernel_modules(self) -> None:
        payload = RepoGraphView().build_payload()
        module_ids = {item["id"] for item in payload["modules"]}

        self.assertIn("execution_lab", module_ids)
        self.assertIn("lab_benchmarks", module_ids)
        self.assertIn("llm_serving", module_ids)
        self.assertIn("self_model", module_ids)
        self.assertIn("seaf_agents", module_ids)
        self.assertIn("contracts_config", module_ids)
        self.assertIn("hardware_interface", module_ids)
        self.assertIn("apps_surface", module_ids)
        self.assertGreaterEqual(payload["summary"]["module_count"], 20)
        modules_by_id = {item["id"]: item for item in payload["modules"]}
        self.assertEqual(modules_by_id["orchestrator_kernel"]["ecosystem_layer"], "kernel")
        self.assertEqual(modules_by_id["orchestrator_kernel"]["architecture_path"], "ecosystem.kernel.orchestrator")
        self.assertEqual(modules_by_id["memory_knowledge"]["domain_module"], "memory")
        self.assertEqual(modules_by_id["memory_knowledge"]["architecture_path"], "ecosystem.domains.memory")
        self.assertEqual(modules_by_id["execution_lab"]["domain_module"], "execution")
        self.assertEqual(modules_by_id["lab_benchmarks"]["domain_module"], "evaluation")
        self.assertEqual(modules_by_id["research_self_evolution"]["domain_module"], "evolution")
        self.assertEqual(modules_by_id["browser_automation"]["domain_module"], "desktop_control")
        self.assertIn("ecosystem_layers", payload)
        self.assertGreaterEqual(payload["summary"]["ecosystem_layer_count"], 5)
        self.assertGreaterEqual(payload["summary"]["domain_module_count"], 10)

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
        self.assertEqual(nodes_by_id["module:alpha"]["ecosystem_layer"], "core")
        self.assertEqual(nodes_by_id["module:alpha"]["domain_module"], "alpha")
        self.assertIn("capability:alpha:alpha-plan", nodes_by_id)
        self.assertIn("capability:beta:beta-read", nodes_by_id)
        self.assertIn("flow:alpha_loop|module:alpha|flow", edges_by_id)
        self.assertIn("module:alpha|module:beta|sequence", edges_by_id)

    def test_scope_resolver_maps_lab_task_to_lab_benchmarks(self) -> None:
        scope = ScopeResolver().resolve_scope(
            task_text="audit lab benchmark readiness and terminal bench adapters",
            mode="audit",
        )

        self.assertEqual(scope["mode"], "repo_audit")
        self.assertEqual(scope["target_module"], "lab_benchmarks")
        self.assertIn("ecosystem/evaluation_layer/benchmarks", scope["allowed_paths"])
        self.assertIn("ecosystem/skills/execution_lab.py", scope["allowed_paths"])
        self.assertTrue(any(path.startswith("tests/") for path in scope["tests"]))
        self.assertTrue(scope["graph_policy"]["must_use_graph_first"])

    def test_scope_resolver_uses_current_file_as_strong_scope_signal(self) -> None:
        scope = ScopeResolver().resolve_scope(
            task_text="review this module",
            current_file="ecosystem/runtime/kernel_router.py",
            mode="review",
        )

        self.assertEqual(scope["mode"], "module_review")
        self.assertEqual(scope["target_module"], "orchestrator_kernel")
        self.assertIn("ecosystem/runtime", scope["allowed_paths"])
        self.assertIn("ecosystem/runtime/__init__.py", scope["read_order"])


if __name__ == "__main__":
    unittest.main()
