import json
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.intelligence.self_model import (
    SelfModelIndexer,
    SelfModelManifestWriter,
    SelfRouteIndex,
    SelfStateSchemaIndex,
)


class SelfModelInventoryTests(unittest.TestCase):
    def test_indexer_writes_inventory_with_core_modules_and_routes(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"self_model_inventory_{uuid.uuid4().hex}"
        indexer = SelfModelIndexer(root_dir=settings.root_dir, state_dir=state_dir)

        snapshot, path = indexer.write()

        self.assertTrue(path.endswith("self_model_inventory.json"))
        self.assertGreater(snapshot.module_count, 0)
        self.assertGreater(snapshot.route_count, 0)
        self.assertTrue(any(item.path == "ecosystem/runtime/orchestrator.py" for item in snapshot.modules))
        self.assertTrue(any(item.path == "ecosystem/kernel/intent/routing.py" for item in snapshot.modules))
        self.assertTrue(any(item.path == "/health" and "GET" in item.methods for item in snapshot.routes))

        payload = json.loads((state_dir / "self_model_inventory.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["module_count"], snapshot.module_count)
        self.assertEqual(payload["route_count"], snapshot.route_count)

    def test_indexer_captures_scripts_and_documentation(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"self_model_assets_{uuid.uuid4().hex}"
        indexer = SelfModelIndexer(root_dir=settings.root_dir, state_dir=state_dir)

        snapshot = indexer.build()

        self.assertTrue(any(item.path == "scripts/run_runtime_service.ps1" for item in snapshot.scripts))
        self.assertEqual(snapshot.static_page_count, 0)
        self.assertGreater(snapshot.documentation_count, 0)
        self.assertTrue(any(item.path == "README.md" for item in snapshot.documentation))

    def test_route_and_state_schema_manifests_are_written(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"self_model_manifests_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "sample_state.json").write_text(
            json.dumps({"status": "ok", "items": []}, ensure_ascii=False),
            encoding="utf-8",
        )

        inventory, inventory_path = SelfModelIndexer(root_dir=settings.root_dir, state_dir=state_dir).write()
        route_payload, route_path = SelfRouteIndex(root_dir=settings.root_dir, state_dir=state_dir).write()
        schema_payload, schema_path = SelfStateSchemaIndex(state_dir=state_dir).write()
        manifest_payload, manifest_path = SelfModelManifestWriter(state_dir=state_dir).write(
            inventory_path=inventory_path,
            route_index_path=route_path,
            state_schema_path=schema_path,
            inventory_summary=json.loads((state_dir / "self_model_inventory.json").read_text(encoding="utf-8")),
        )

        self.assertGreater(route_payload["route_count"], 0)
        self.assertTrue(any(item["path"] == "/health" for item in route_payload["items"]))
        self.assertTrue(any(item["name"] == "sample_state.json" for item in schema_payload["items"]))
        self.assertEqual(manifest_payload["module_count"], inventory.module_count)
        self.assertTrue(manifest_path.endswith("self_model_manifest.json"))


if __name__ == "__main__":
    unittest.main()
