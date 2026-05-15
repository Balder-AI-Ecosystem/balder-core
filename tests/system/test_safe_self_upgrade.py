import unittest
import uuid
from pathlib import Path
import shutil
import json
from types import SimpleNamespace

from ecosystem.config import get_settings
from ecosystem.self_upgrade.engine import SCENARIOS, SafeSelfUpgradePipeline


SAMPLE_PROMPT_UTILS = """def _format_model_error(exc: Exception) -> str:
    detail = str(exc).strip() or exc.__class__.__name__
    return (
        "Local model request failed or is still loading. "
        f"JARVIS chÆ°a nháº­n Ä‘Æ°á»£c pháº£n há»“i á»•n Ä‘á»‹nh tá»« model cá»¥c bá»™. Chi tiáº¿t: {detail}"
    )

async def run_lab_loop(goal: str, client, context: str = "") -> str:
    return goal
"""


class SafeSelfUpgradeScenarioTests(unittest.TestCase):
    def test_detects_readable_model_error_upgrade_candidate(self) -> None:
        root = self._make_workspace()
        target = root / "ecosystem" / "runtime" / "orchestrator_prompt_utils.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(SAMPLE_PROMPT_UTILS, encoding="utf-8")

        scenario = next(item for item in SCENARIOS if item.scenario_id == "readable_model_error_message")
        self.assertTrue(scenario.detect(root))

    def test_apply_readable_model_error_scenario_rewrites_message(self) -> None:
        root = self._make_workspace()
        target = root / "ecosystem" / "runtime" / "orchestrator_prompt_utils.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(SAMPLE_PROMPT_UTILS, encoding="utf-8")

        scenario = next(item for item in SCENARIOS if item.scenario_id == "readable_model_error_message")
        changed = scenario.apply(root)
        updated = target.read_text(encoding="utf-8")

        self.assertEqual(changed, ["ecosystem/runtime/orchestrator_prompt_utils.py"])
        self.assertIn("JARVIS chua nhan duoc phan hoi on dinh tu model cuc bo.", updated)
        self.assertNotIn("chÆ", updated)

    def test_rollback_manifest_records_backup_and_current_hashes(self) -> None:
        root = self._make_workspace()
        target = root / "ecosystem" / "runtime" / "orchestrator_prompt_utils.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(SAMPLE_PROMPT_UTILS, encoding="utf-8")
        scenario = next(item for item in SCENARIOS if item.scenario_id == "readable_model_error_message")
        pipeline = SafeSelfUpgradePipeline()
        pipeline.settings = SimpleNamespace(root_dir=root, tmp_dir=root / "tmp")
        pipeline.run_root = root / "run"

        backups = pipeline._backup_files(list(scenario.allowed_paths))
        scenario.apply(root)
        manifest_path = pipeline._write_rollback_manifest(
            scenario=scenario,
            backups=backups,
            applied_paths=["ecosystem/runtime/orchestrator_prompt_utils.py"],
            rollback_triggered=False,
            success=True,
            reasoning="test",
        )

        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        self.assertEqual(manifest["rollback_tier"], "repo_snapshot")
        self.assertFalse(manifest["rollback_triggered"])
        self.assertEqual(manifest["files"][0]["path"], "ecosystem/runtime/orchestrator_prompt_utils.py")
        self.assertTrue(manifest["files"][0]["changed"])

    def _make_workspace(self) -> Path:
        settings = get_settings()
        root = settings.tmp_dir / f"safe_upgrade_test_{uuid.uuid4().hex}"
        root.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: self._cleanup(root))
        return root

    def _cleanup(self, root: Path) -> None:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
