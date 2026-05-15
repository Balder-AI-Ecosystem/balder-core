import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from ecosystem.config import get_settings
from ecosystem.domains.memory import MemoryKnowledgeModule


class MemoryKnowledgeModuleTests(unittest.IsolatedAsyncioTestCase):
    def test_module_manifest_is_valid(self) -> None:
        module = MemoryKnowledgeModule()

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "memory_knowledge")
        self.assertIn("memory_knowledge.retrieve_context", manifest.capability_names())
        self.assertIn("memory_knowledge.navigation_memory", manifest.task_types)

    def test_history_factory_is_used_for_session_scoped_history(self) -> None:
        settings = get_settings()
        calls: list[tuple[object, str | None]] = []

        def fake_history_factory(active_settings, session_id=None):
            calls.append((active_settings, session_id))
            return {"session_id": session_id}

        module = MemoryKnowledgeModule(settings=settings, history_factory=fake_history_factory)

        history = module.history(session_id="operator-a")

        self.assertEqual(history["session_id"], "operator-a")
        self.assertEqual(calls[0][0], settings)
        self.assertEqual(calls[0][1], "operator-a")

    def test_runtime_snapshot_aligns_with_health(self) -> None:
        settings = get_settings()
        module = MemoryKnowledgeModule(
            settings=settings,
            knowledge_base_factory=lambda: SimpleNamespace(
                status=lambda: {
                    "documents": 3,
                    "zones": {},
                    "lanes": {},
                    "roots": {
                        "local": str(settings.knowledge_dir),
                        "external_brain": str(settings.external_brain_dir),
                    },
                }
            ),
            navigation_memory_factory=lambda **_kwargs: SimpleNamespace(storage_path=Path("nav.json")),
        )
        payload = module.runtime_snapshot()
        self.assertEqual(payload["status"], "available")
        self.assertTrue(payload["available"])
        self.assertEqual(payload["counters"]["document_count"], 3)
        self.assertIn("updated_at", payload)
        self.assertEqual(payload["evidence"]["navigation_path"], "nav.json")

    def test_health_snapshot_reflects_memory_roots_and_navigation_path(self) -> None:
        settings = get_settings()
        module = MemoryKnowledgeModule(
            settings=settings,
            knowledge_base_factory=lambda: SimpleNamespace(
                status=lambda: {
                    "documents": 12,
                    "zones": {"local.references": 4},
                    "lanes": {"local.core": 3},
                    "roots": {
                        "local": str(settings.knowledge_dir),
                        "external_brain": str(settings.external_brain_dir),
                    },
                }
            ),
            navigation_memory_factory=lambda **_kwargs: SimpleNamespace(
                storage_path=Path("runtime/data/external_brain/user/navigation/destinations.json")
            ),
        )

        health = module.health_snapshot()

        self.assertEqual(health.validate(), [])
        self.assertEqual(health.status, "available")
        self.assertTrue(health.available)
        self.assertEqual(health.counters["document_count"], 12)
        self.assertIn("navigation", health.evidence["navigation_path"])
        self.assertEqual(health.evidence["roots"]["local"], str(settings.knowledge_dir))

    async def test_recover_knowledge_returns_context_and_hits(self) -> None:
        module = MemoryKnowledgeModule()
        kb = SimpleNamespace()
        module.build_knowledge_context = AsyncMock(return_value="knowledge context")
        module.search_knowledge = AsyncMock(return_value=[SimpleNamespace(path="doc.md")])

        recovery = await module.recover_knowledge(kb, "module boundary")

        self.assertEqual(recovery["context"], "knowledge context")
        self.assertEqual(len(recovery["hits"]), 1)
        module.build_knowledge_context.assert_awaited_once()
        module.search_knowledge.assert_awaited_once()

    def test_navigation_wrappers_delegate_to_navigation_memory(self) -> None:
        navigation_memory = SimpleNamespace(
            parse_save_request=lambda message: {"kind": "save", "message": message},
            upsert_destination=lambda request: {"operation": "created", "request": request},
            parse_read_request=lambda message, **kwargs: {"kind": "read", "message": message, "kwargs": kwargs},
            parse_interaction_request=lambda message, **kwargs: {"kind": "interaction", "message": message, "kwargs": kwargs},
            parse_workflow_clauses=lambda message: ("mo facebook", "click dang nhap") if message else None,
            resolve_open_target=lambda query: {"query": query, "target": "https://example.com"},
        )
        module = MemoryKnowledgeModule()

        self.assertEqual(module.parse_navigation_save_request(navigation_memory, "luu demo"), {"kind": "save", "message": "luu demo"})
        self.assertEqual(
            module.upsert_navigation_destination(navigation_memory, {"title": "demo"}),
            {"operation": "created", "request": {"title": "demo"}},
        )
        self.assertEqual(
            module.parse_navigation_read_request(navigation_memory, "doc demo", default_title="Demo")["kind"],
            "read",
        )
        self.assertEqual(
            module.parse_navigation_interaction_request(navigation_memory, "click demo", default_title="Demo")["kind"],
            "interaction",
        )
        self.assertEqual(
            module.parse_navigation_workflow_clauses(navigation_memory, "mo facebook roi click dang nhap"),
            ("mo facebook", "click dang nhap"),
        )
        self.assertEqual(
            module.resolve_navigation_open_target(navigation_memory, "facebook")["target"],
            "https://example.com",
        )


if __name__ == "__main__":
    unittest.main()
