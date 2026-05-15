import unittest
from pathlib import Path
from unittest.mock import patch

from ecosystem.intelligence.self_model import SelfQueryRouter
from ecosystem.runtime.orchestrator_self_query import (
    _direct_self_query_response,
    _self_query_should_override,
)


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
                    "imports": ["ecosystem.kernel.intent", "ecosystem.domains.memory.knowledge"],
                    "symbols": [{"name": "run_turn", "kind": "async_function", "lineno": 120}],
                    "exported_names": [],
                    "routes": [],
                    "parse_error": None,
                },
                {
                    "path": "ecosystem/kernel/intent/routing.py",
                    "module_id": "ecosystem.kernel.intent.routing",
                    "artifact_type": "python_module",
                    "live_lane": "core",
                    "verified_from": "filesystem",
                    "imports": ["ecosystem.kernel.constants"],
                    "symbols": [{"name": "analyze_intent", "kind": "async_function", "lineno": 71}],
                    "exported_names": [],
                    "routes": [],
                    "parse_error": None,
                },
                {
                    "path": "ecosystem/domains/memory/history.py",
                    "module_id": "ecosystem.domains.memory.history",
                    "artifact_type": "python_module",
                    "live_lane": "system",
                    "verified_from": "filesystem",
                    "imports": [],
                    "symbols": [{"name": "ChatHistory", "kind": "class", "lineno": 10}],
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
                },
                {
                    "path": "/chat",
                    "methods": ["POST"],
                    "handler": "chat",
                    "lineno": 1643,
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

    def test_showcase_orchestrator_location_query_uses_module_inventory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("orchestrator nam o dau?")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "implementation_query")
        self.assertTrue(_self_query_should_override(decision))
        direct = _direct_self_query_response(decision) or ""
        self.assertIn("ecosystem/runtime/orchestrator.py", direct)
        self.assertIn("run_turn", direct)
        self.assertIn("verified_from_code", direct)

    def test_dashboard_intent_router_query_uses_intent_routing_module(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route(
                "Module IntentRouter nam o dau? File cau hinh router nam o duong dan nao va xu ly bao nhieu mode?"
            )

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "implementation_query")
        direct = _direct_self_query_response(decision) or ""
        self.assertIn("ecosystem/kernel/intent/routing.py", direct)
        self.assertIn("ecosystem/kernel/constants.py", direct)
        self.assertIn("5 mode", direct)

    def test_showcase_chat_route_query_returns_handler_owner_and_line(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("route /api/chat xu ly the nao?")

        direct = _direct_self_query_response(decision) or ""
        self.assertEqual(decision.query_type, "implementation_query")
        self.assertIn("apps/api.py:1643", direct)
        self.assertIn("handler `chat`", direct)

    def test_showcase_chat_route_typo_router_still_uses_self_model(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("router/api/chat xu ly nhu the nao")

        direct = _direct_self_query_response(decision) or ""
        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "implementation_query")
        self.assertTrue(_self_query_should_override(decision))
        self.assertIn("apps/api.py:1643", direct)
        self.assertIn("handler `chat`", direct)

    def test_showcase_last_error_query_uses_incident_store_and_trace_replay(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("loi cuoi cung la gi?")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "incident_query")
        self.assertTrue(_self_query_should_override(decision))
        direct = _direct_self_query_response(decision) or ""
        self.assertIn("ollama_server", direct)
        self.assertIn("model down", direct)

    def test_generic_timeout_debug_request_does_not_override_to_incident_query(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("javis hay tim loi xem vi sao xu ly turn lau va bi timeout")

        self.assertFalse(decision.activated)
        self.assertEqual(decision.query_type, "non_self_query")

    def test_showcase_memory_architecture_query_uses_topology_not_generic_memory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("kien truc memory gom nhung gi?")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "topology_query")
        self.assertTrue(_self_query_should_override(decision))
        direct = _direct_self_query_response(decision) or ""
        self.assertIn("Kien truc memory cua JARVIS", direct)
        self.assertIn("ecosystem/domains/memory/history.py", direct)
        self.assertIn("history/session memory", direct)
        self.assertIn("verified_from_code", direct)

    def test_self_visibility_question_uses_graph_trace_and_inventory(self) -> None:
        router = SelfQueryRouter(root_dir=self.root_dir, state_dir=self.state_dir)

        with patch.object(router, "_load_json", side_effect=self._load_json):
            decision = router.route("javis ban co nhin duoc he thong cua minh ko?")

        self.assertTrue(decision.activated)
        self.assertEqual(decision.query_type, "topology_query")
        self.assertEqual(decision.claim_label, "inferred_from_graph_or_trace")
        self.assertTrue(_self_query_should_override(decision))
        direct = _direct_self_query_response(decision) or ""
        self.assertIn("bounded self-model", direct)
        self.assertIn("self_model_inventory.json", direct)
        self.assertIn("graph/trace_id", direct)
        self.assertIn("allowed paths", direct)
        self.assertIn("inferred_from_graph_or_trace", direct)

    def _load_json(self, path: Path) -> dict:
        return self.payloads.get(Path(path).name, {})


if __name__ == "__main__":
    unittest.main()
