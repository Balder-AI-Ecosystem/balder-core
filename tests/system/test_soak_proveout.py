import json
import shutil
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.regression import SoakProveOutRunner


class SoakProveOutTests(unittest.TestCase):
    def test_proveout_passes_when_recent_history_covers_required_window(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"soak_proveout_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now(timezone.utc)
            campaigns = [
                {
                    "campaign_id": "c1",
                    "updated_at": (now - timedelta(hours=4)).isoformat(),
                    "started_at": (now - timedelta(hours=4, minutes=10)).isoformat(),
                    "ended_at": (now - timedelta(hours=4)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c1.md",
                },
                {
                    "campaign_id": "c2",
                    "updated_at": (now - timedelta(hours=2)).isoformat(),
                    "started_at": (now - timedelta(hours=2, minutes=5)).isoformat(),
                    "ended_at": (now - timedelta(hours=2)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c2.md",
                },
                {
                    "campaign_id": "c3",
                    "updated_at": (now - timedelta(minutes=5)).isoformat(),
                    "started_at": (now - timedelta(minutes=10)).isoformat(),
                    "ended_at": (now - timedelta(minutes=5)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c3.md",
                },
            ]
            history_path = state_dir / "soak_campaign_history.jsonl"
            history_path.write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in campaigns) + "\n",
                encoding="utf-8",
            )

            runner = SoakProveOutRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            payload = runner.run(required_campaigns=3, required_hours=3.5, freshness_hours=12)

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["evaluated_campaigns"], 3)
            self.assertEqual(payload["non_pass_campaigns"], 0)
            self.assertTrue(payload["gap_ok"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_proveout_degrades_when_window_is_insufficient(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"soak_proveout_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now(timezone.utc)
            campaigns = [
                {
                    "campaign_id": "c1",
                    "updated_at": (now - timedelta(minutes=10)).isoformat(),
                    "started_at": (now - timedelta(minutes=12)).isoformat(),
                    "ended_at": (now - timedelta(minutes=10)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c1.md",
                },
                {
                    "campaign_id": "c2",
                    "updated_at": (now - timedelta(minutes=2)).isoformat(),
                    "started_at": (now - timedelta(minutes=5)).isoformat(),
                    "ended_at": (now - timedelta(minutes=2)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c2.md",
                },
            ]
            history_path = state_dir / "soak_campaign_history.jsonl"
            history_path.write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in campaigns) + "\n",
                encoding="utf-8",
            )

            runner = SoakProveOutRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            payload = runner.run(required_campaigns=2, required_hours=1.0, freshness_hours=12)

            self.assertEqual(payload["overall_status"], "degraded")
            self.assertIn("required prove-out window", payload["reason"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_proveout_degrades_when_recent_history_has_large_gap(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"soak_proveout_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now(timezone.utc)
            campaigns = [
                {
                    "campaign_id": "c1",
                    "updated_at": (now - timedelta(hours=10)).isoformat(),
                    "started_at": (now - timedelta(hours=10, minutes=10)).isoformat(),
                    "ended_at": (now - timedelta(hours=10)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c1.md",
                },
                {
                    "campaign_id": "c2",
                    "updated_at": (now - timedelta(hours=5)).isoformat(),
                    "started_at": (now - timedelta(hours=5, minutes=5)).isoformat(),
                    "ended_at": (now - timedelta(hours=5)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c2.md",
                },
                {
                    "campaign_id": "c3",
                    "updated_at": (now - timedelta(minutes=5)).isoformat(),
                    "started_at": (now - timedelta(minutes=10)).isoformat(),
                    "ended_at": (now - timedelta(minutes=5)).isoformat(),
                    "overall_status": "pass",
                    "report_path": "c3.md",
                },
            ]
            history_path = state_dir / "soak_campaign_history.jsonl"
            history_path.write_text(
                "\n".join(json.dumps(item, ensure_ascii=False) for item in campaigns) + "\n",
                encoding="utf-8",
            )

            runner = SoakProveOutRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            payload = runner.run(required_campaigns=3, required_hours=4.0, freshness_hours=12, max_gap_hours=2.0)

            self.assertEqual(payload["overall_status"], "degraded")
            self.assertFalse(payload["gap_ok"])
            self.assertIn("gap", payload["reason"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_proveout_falls_back_to_latest_campaign_when_history_is_missing(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"soak_proveout_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            outputs_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now(timezone.utc)
            (state_dir / "latest_soak_campaign.json").write_text(
                json.dumps(
                    {
                        "campaign_id": "legacy-c1",
                        "updated_at": (now - timedelta(minutes=5)).isoformat(),
                        "started_at": (now - timedelta(minutes=10)).isoformat(),
                        "ended_at": (now - timedelta(minutes=5)).isoformat(),
                        "overall_status": "pass",
                        "report_path": "legacy.md",
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            runner = SoakProveOutRunner(state_dir=state_dir, outputs_dir=outputs_dir)
            payload = runner.run(required_campaigns=1, required_hours=0.0, freshness_hours=12)

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["campaign_ids"], ["legacy-c1"])
        finally:
            shutil.rmtree(root, ignore_errors=True)
