import unittest
from pathlib import Path
from unittest.mock import patch

from ecosystem.self_model.router import SelfQueryRouter


class SelfModelRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root_dir = Path.cwd()
        self.state_dir = self.root_dir / "runtime" / "state"
        watchdog_path = self.state_dir / "runtime_watchdog_status.json"
        inventory = {
            "generated_at": "2026-04-07T00:00:00+00:00",
            "root_dir": str(self.root_dir),
            "module_count": 2,
            "route_count": 1,
            "script_count": 1,
            "static_page_count": 0,
            "documentation_count": 1,
            "modules": [
                {
                    "path": "apps/api.py",
                    "module_id": "apps.api",
                    "artifact_type": "python_module",
                    "live_lane": "entry",
                    "verified_from": "filesystem",
                    "imports": ["ecosystem.runtime.orchestrator"],
                    "symbols": [{"name": "health", "kind": "async_function", "lineno": 12}],
                    "exported_names": [],
                    "routes": [
                        {
                            "path": "/health",
                            "methods": ["GET"],
                            "handler": "health",
                            "lineno": 12,
                            "owner_path": "apps/api.py",
                        }
                    ],
                    "parse_error": None,
                },
                {
                    "path": "ecosystem/runtime/orchestrator.py",
                    "module_id": "ecosystem.runtime.orchestrator",
                    "artifact_type": "python_module",
                    "live_lane": "core",
                    "verified_from": "filesystem",
                    "imports": ["ecosystem.cognition.intent", "ecosystem.memory.knowledge"],
                    "symbols": [{"name": "run_turn", "kind": "async_function", "lineno": 120}],
                    "exported_names": [],
                    "routes": [],
                    "parse_error": None,
                },
            ],
            "routes": [
                {
                    "path": "/health",
                    "methods": ["GET"],
                    "handler": "health",
                    "lineno": 12,
                    "owner_path": "apps/api.py",
                }
            ],
            "scripts": [
                {
                    "path": "scripts/run_runtime_service.ps1",
                    "kind": "powershell_script",
                    "verified_from": "filesystem",
                }
            ],
            "static_pages": [],
            "documentation": [
                {
                    "path": "docs/ARCHITECTURE.md",
                    "verified_from": "filesystem",
                }
            ],
        }
        routes = {
            "generated_at": "2026-04-07T00:00:00+00:00",
            "root_dir": str(self.root_dir),
            "route_count": 1,
            "items": inventory["routes"],
        }
        state_schema = {
            "generated_at": "2026-04-07T00:00:00+00:00",
            "state_dir": str(self.state_dir),
            "file_count": 1,
            "items": [
                {
                    "path": str(watchdog_path),
                    "name": "runtime_watchdog_status.json",
                    "top_level_keys": ["updated_at", "status", "message", "scheduler_running"],
                    "value_types": {
                        "updated_at": "str",
                        "status": "str",
                        "message": "str",
                        "scheduler_running": "bool",
                    },
                }
            ],
        }
        self.payloads = {
            "self_model_inventory.json": inventory,
            "self_model_routes.json": routes,
            "self_model_state_schema.json": state_schema,
            "runtime_watchdog_status.json": {
                "updated_at": "2026-04-07T00:00:00+00:00",
                "status": "healthy",
                "message": "Runtime watchdog healthy.",
                "scheduler_running": True,
            },
            "graph_incidents.json": {
                "updated_at": "2026-04-07T00:00:00+00:00",
                "items": [
                    {
                        "trace_id": "chat-1",
                        "flow_id": "chat",
                        "status": "completed",
                        "last_message": "hello",
                        "root_cause": {
                            "node_id": "reasoning",
                            "suspected_dependency": "ollama_server",
                            "error_message": "model down",
                        },
                    }
                ],
            },
            "latest_trace_replay.json": {
                "trace_id": "chat-1",
                "flow_id": "chat",
                "trace_status": "completed",
                "root_cause": {
                    "node_id": "reasoning",
                    "suspected_dependency": "ollama_server",
                    "error_message": "model down",
                },
            },
            "latest_trace_compare.json": {
                "before_trace_id": "chat-0",
                "after_trace_id": "chat-1",
                "resolved": False,
                "status_changed": True,
                "remaining_failed_nodes": ["reasoning"],
            },
        }

    def test_route_for_implementation_query_uses_code_inventory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("route /health nam o dau")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "implementation_query")
        self.assertIn("verified_from_code", decision.context)
        self.assertIn("/health", decision.context)
        self.assertIn("apps/api.py", decision.context)

    def test_external_benchmark_task_does_not_activate_self_inventory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        decision = router.route(
            "BENCHMARK_MODE: external_repo_task\n"
            "Standard benchmark smoke: SWE-bench Verified.\n"
            "Repository: astropy/astropy\n"
            "Instance: astropy__astropy-12907\n"
            "Issue:\n"
            "Modeling's separability_matrix fails for astropy/modeling/separable.py"
        )

        self.assertFalse(decision.activated)
        self.assertEqual(decision.query_type, "external_repo_task")
        self.assertEqual(decision.claim_label, "external_task_not_self_model")

    def test_external_code_path_without_self_signal_does_not_activate_self_inventory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("fix astropy/modeling/separable.py for nested compound models")

        self.assertFalse(decision.activated)

    def test_route_for_runtime_state_query_uses_live_state(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("watchdog dang healthy khong")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "runtime_state_query")
        self.assertIn("verified_from_runtime_state", decision.context)
        self.assertIn("runtime_watchdog_status.json", decision.context)
        self.assertIn('status="healthy"', decision.context)

    def test_route_for_documentation_query_uses_docs_inventory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            with patch.object(router, "_read_excerpt", return_value="# Architecture\nSystem overview"):
                decision = router.route("doc architecture.md noi gi va danh gia giup toi")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "documentation_query")
        self.assertIn("docs/ARCHITECTURE.md", decision.context)
        self.assertIn("DOCUMENT_EXCERPT", decision.context)

    def test_route_for_incident_query_uses_trace_artifacts(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("loi moi nhat do dependency nao gay ra")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "incident_query")
        self.assertIn("inferred_from_graph_or_trace", decision.context)
        self.assertIn("ollama_server", decision.context)
        self.assertIn("trace_replay", decision.context)

    def _load_json(self, path: Path) -> dict:
        return self.payloads.get(Path(path).name, {})


if __name__ == "__main__":
    unittest.main()
