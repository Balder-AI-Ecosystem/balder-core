import json
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.memory.knowledge import KnowledgeBase
from ecosystem.memory.lanes import ProceduralBrainManager, UserBrainManager
from ecosystem.self_model.exporter import SelfBrainExporter


class SelfBrainExportTests(unittest.TestCase):
    def test_exporter_writes_self_lane_artifacts_without_live_state_values(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"self_brain_export_{uuid.uuid4().hex}"
        state_dir = root / "state"
        external_root = root / "external"
        state_dir.mkdir(parents=True, exist_ok=True)

        inventory_path = state_dir / "self_model_inventory.json"
        route_index_path = state_dir / "self_model_routes.json"
        state_schema_path = state_dir / "self_model_state_schema.json"
        manifest_path = state_dir / "self_model_manifest.json"

        inventory_path.write_text(
            json.dumps({"module_count": 2, "route_count": 1, "script_count": 1, "static_page_count": 0, "modules": []}),
            encoding="utf-8",
        )
        route_index_path.write_text(json.dumps({"route_count": 1, "items": [{"path": "/health"}]}), encoding="utf-8")
        state_schema_path.write_text(
            json.dumps({"items": [{"name": "runtime_watchdog_status.json", "top_level_keys": ["status", "message"]}]}),
            encoding="utf-8",
        )
        manifest_path.write_text(json.dumps({"truth_hierarchy": ["filesystem_source_code", "runtime_state"]}), encoding="utf-8")

        result = SelfBrainExporter(external_brain_dir=external_root, state_dir=state_dir).export(
            inventory_path=str(inventory_path),
            route_index_path=str(route_index_path),
            state_schema_path=str(state_schema_path),
            manifest_path=str(manifest_path),
        )

        self.assertTrue(Path(result.manifest_path).exists())
        self.assertEqual(result.exported_count, 4)
        constraints = json.loads((external_root / "self" / "constraints" / "runtime_state_schema.json").read_text(encoding="utf-8"))
        self.assertIn("not copied into canonical self-brain artifacts", json.loads(Path(result.manifest_path).read_text(encoding="utf-8"))["note"])
        self.assertEqual(constraints["items"][0]["name"], "runtime_watchdog_status.json")


class LaneManagerTests(unittest.TestCase):
    def test_user_and_procedural_managers_write_searchable_lane_artifacts(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"lane_managers_{uuid.uuid4().hex}"
        local_root = root / "local"
        external_root = root / "external"

        procedural = ProceduralBrainManager(external_brain_dir=external_root, state_dir=root / "state")
        legacy_workflow = external_root / "skills_library" / "workflows" / "release.md"
        legacy_workflow.parent.mkdir(parents=True, exist_ok=True)
        legacy_workflow.write_text(
            "# Release Workflow\n## Summary\nLam sao chay release workflow cho runtime agent.\n\nBuoc 1: run tests.",
            encoding="utf-8",
        )
        promoted = procedural.promote_legacy_artifacts()

        user = UserBrainManager(external_brain_dir=external_root)
        goal_result = user.write_goal(
            title="Muc tieu dai han cua toi",
            detail="On dinh runtime va external brain cho Project Phoenix.",
            tags=["project_phoenix"],
        )

        kb = KnowledgeBase(root=local_root, external_root=external_root)
        procedural_hits = kb.search("lam sao chay release workflow", top_k=4)
        procedural_lanes = [hit.lane for hit in procedural_hits if hit.source == "external_brain"]
        self.assertTrue(promoted["promoted_count"] >= 1)
        self.assertIn("procedural", procedural_lanes)
        self.assertEqual(kb.last_query_plan["primary_lane"], "procedural")

        user_hits = kb.search("muc tieu dai han cua toi", top_k=4)
        user_lanes = [hit.lane for hit in user_hits if hit.path == Path(goal_result.path).relative_to(external_root).as_posix()]
        self.assertEqual(kb.last_query_plan["primary_lane"], "user")
        self.assertIn("user", user_lanes)


if __name__ == "__main__":
    unittest.main()
