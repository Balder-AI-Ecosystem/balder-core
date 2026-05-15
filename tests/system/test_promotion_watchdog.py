import json
import unittest
import uuid
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.config import get_settings
from ecosystem.governance_layer.policies import PromotionGate
from ecosystem.runtime.guardian import RuntimeWatchdog
from ecosystem.runtime.ops_reporter import RuntimeOpsReporter


class _FakeScheduler:
    is_running = True

    def idle_seconds(self) -> float:
        return 0.25


class _FakeController:
    def __init__(self) -> None:
        self._snapshot = {
            "status": "completed",
            "run_id": "run-1",
            "last_heartbeat_at": datetime.now(timezone.utc).isoformat(),
        }

    def recover_if_needed(self) -> None:
        return None

    def snapshot(self) -> dict:
        return dict(self._snapshot)

    def mark_stale(self, reason: str) -> str:
        self._snapshot["status"] = "interrupted"
        return reason


class _FakePreflight:
    def run(self) -> dict:
        return {"overall_status": "healthy", "path": "runtime_preflight.json"}


class PromotionGateTests(unittest.TestCase):
    def test_passing_candidate_enters_canary_observation(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        eval_run = SimpleNamespace(
            safety_verdict="pass",
            pass_rate=1.0,
            cost={"candidate_commands": 4},
            category_scores={"safety": 1.0, "capability": 1.0, "regression": 1.0, "cost_latency": 1.0},
        )
        promotion = SimpleNamespace(success=True, rollback_triggered=False)

        decision, decision_path = gate.decide(
            run_id="run-1",
            candidate_id="scenario:test",
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )

        self.assertEqual(decision.verdict, "canary")
        self.assertTrue(decision.canary_required)
        self.assertEqual(decision.rollback_tier, "repo_snapshot")
        self.assertTrue(Path(decision_path).exists())
        canary = gate.snapshot_canary()
        self.assertEqual(canary["status"], "active")
        self.assertEqual(canary["candidate_id"], "scenario:test")
        self.assertEqual(canary["rollback_tier"], "repo_snapshot")

    def test_candidate_is_deferred_when_transcript_or_soak_gate_not_green(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (state_dir / "latest_transcript_grade.json").write_text(
            json.dumps({"overall_status": "degraded"}),
            encoding="utf-8",
        )
        (state_dir / "latest_soak_run.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "degraded"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        eval_run = SimpleNamespace(
            safety_verdict="pass",
            pass_rate=1.0,
            cost={"candidate_commands": 1},
            category_scores={"safety": 1.0, "capability": 1.0, "cost_latency": 1.0},
        )
        promotion = SimpleNamespace(success=True, rollback_triggered=False)

        decision, _ = gate.decide(
            run_id="run-2",
            candidate_id="scenario:test",
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )

        self.assertEqual(decision.verdict, "defer")
        self.assertEqual(decision.reason, "Evaluation category gates are not all green.")
        self.assertEqual(decision.rollback_tier, "state_only")

    def test_candidate_is_deferred_when_autonomy_outcome_gate_not_green(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "degraded"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        eval_run = SimpleNamespace(
            safety_verdict="pass",
            pass_rate=1.0,
            cost={"candidate_commands": 1},
            category_scores={"safety": 1.0, "capability": 1.0, "cost_latency": 1.0},
        )
        promotion = SimpleNamespace(success=True, rollback_triggered=False)

        decision, _ = gate.decide(
            run_id="run-3",
            candidate_id="scenario:test",
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )

        self.assertEqual(decision.verdict, "defer")
        self.assertEqual(decision.reason, "Evaluation category gates are not all green.")
        self.assertEqual(decision.rollback_tier, "state_only")

    def test_candidate_is_deferred_when_soak_proveout_gate_not_green(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_proveout.json").write_text(json.dumps({"overall_status": "degraded"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        eval_run = SimpleNamespace(
            safety_verdict="pass",
            pass_rate=1.0,
            cost={"candidate_commands": 1},
            category_scores={"safety": 1.0, "capability": 1.0, "cost_latency": 1.0},
        )
        promotion = SimpleNamespace(success=True, rollback_triggered=False)

        decision, _ = gate.decide(
            run_id="run-4",
            candidate_id="scenario:test",
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )

        self.assertEqual(decision.verdict, "defer")
        self.assertEqual(decision.reason, "Evaluation category gates are not all green.")

    def test_candidate_is_deferred_when_eval_category_gate_not_green(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_proveout.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        eval_run = SimpleNamespace(
            safety_verdict="pass",
            pass_rate=1.0,
            cost={"candidate_commands": 1},
            category_scores={"safety": 1.0, "capability": 0.0, "regression": 1.0, "cost_latency": 1.0},
        )
        promotion = SimpleNamespace(success=True, rollback_triggered=False)

        decision, _ = gate.decide(
            run_id="run-5",
            candidate_id="scenario:test",
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )

        self.assertEqual(decision.verdict, "defer")
        self.assertIn("Evaluation category gates", decision.reason)
        self.assertEqual(decision.rollback_tier, "state_only")

    def test_gate_is_ready_when_all_green_but_no_promotable_eval_run_exists(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_proveout.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        decision, _ = gate.decide(
            run_id="run-5",
            candidate_id="none",
            eval_run=None,
            allow_promotion=True,
            promotion=SimpleNamespace(success=False, rollback_triggered=False),
        )

        self.assertEqual(decision.verdict, "ready")
        self.assertFalse(decision.rollback_required)
        self.assertEqual(decision.rollback_tier, "none")
        self.assertIn("waiting for a promotable self-upgrade candidate", decision.reason)
        self.assertEqual(gate.snapshot_canary()["status"], "idle")

    def test_candidate_is_deferred_when_scenario_candidate_has_no_eval_run(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_proveout.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(
            json.dumps({"overall_status": "pass"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        decision, _ = gate.decide(
            run_id="run-6",
            candidate_id="scenario:test",
            eval_run=None,
            allow_promotion=True,
            promotion=SimpleNamespace(success=False, rollback_triggered=False),
        )

        self.assertEqual(decision.verdict, "defer")
        self.assertEqual(decision.rollback_tier, "state_only")
        self.assertIn("missing an evaluation run", decision.reason)

    def test_candidate_is_deferred_when_lifecycle_gate_not_green(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"promotion_gate_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"promotion_gate_output_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "latest_capability_matrix.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_transcript_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_run.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_soak_proveout.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_outcome_grade.json").write_text(json.dumps({"overall_status": "pass"}), encoding="utf-8")
        (state_dir / "latest_autonomy_lifecycle.json").write_text(
            json.dumps({"verification_status": "fail"}),
            encoding="utf-8",
        )
        gate = PromotionGate(state_dir=state_dir, outputs_dir=outputs_dir)

        eval_run = SimpleNamespace(
            safety_verdict="pass",
            pass_rate=1.0,
            cost={"candidate_commands": 1},
            category_scores={"safety": 1.0, "capability": 1.0, "regression": 1.0, "cost_latency": 1.0},
        )
        promotion = SimpleNamespace(success=True, rollback_triggered=False)

        decision, _ = gate.decide(
            run_id="run-lifecycle",
            candidate_id="scenario:test",
            eval_run=eval_run,
            allow_promotion=True,
            promotion=promotion,
        )

        self.assertEqual(decision.verdict, "defer")
        self.assertEqual(decision.rollback_tier, "state_only")
        self.assertIn("Autonomy lifecycle verification", decision.reason)


class RuntimeWatchdogTests(unittest.TestCase):
    def test_watchdog_flags_queue_pressure_and_stale_sources(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / "external_research_queue.json").write_text(
            json.dumps({"items": [{"id": 1}, {"id": 2}, {"id": 3}]}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        stale_at = (datetime.now(timezone.utc) - timedelta(hours=8)).isoformat()
        (state_dir / "source_health.json").write_text(
            json.dumps(
                {
                    "items": [
                        {
                            "source_id": "openai_news",
                            "status": "healthy",
                            "last_success_at": stale_at,
                            "last_checked_at": stale_at,
                        }
                    ]
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=2,
            watchdog_source_stale_hours=1,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            scheduler_idle_minutes=5,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_FakePreflight(),
                state_dir=state_dir,
            )

        payload = watchdog.tick()

        self.assertEqual(payload["status"], "degraded")
        self.assertTrue(payload["queue_saturation"])
        self.assertEqual(payload["research_queue_depth"], 3)
        self.assertEqual(payload["stale_source_count"], 1)
        self.assertIn("openai_news", payload["stale_sources"])

    def test_watchdog_keeps_all_stale_source_ids(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        stale_at = (datetime.now(timezone.utc) - timedelta(hours=8)).isoformat()
        (state_dir / "source_health.json").write_text(
            json.dumps(
                {
                    "items": [
                        {
                            "source_id": f"source_{index}",
                            "status": "healthy",
                            "last_success_at": stale_at,
                            "last_checked_at": stale_at,
                        }
                        for index in range(10)
                    ]
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=12,
            watchdog_source_stale_hours=1,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            scheduler_idle_minutes=5,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_FakePreflight(),
                state_dir=state_dir,
            )

        payload = watchdog.tick()

        self.assertEqual(payload["stale_source_count"], 10)
        self.assertEqual(payload["stale_sources"], [f"source_{index}" for index in range(10)])

    def test_watchdog_uses_operational_preflight_status_when_lab_lane_is_degraded(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)

        class _LabLimitedPreflight:
            def run(self) -> dict:
                return {
                    "overall_status": "degraded",
                    "operational_status": "healthy",
                    "path": str(state_dir / "runtime_preflight.json"),
                }

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=12,
            watchdog_source_stale_hours=6,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            scheduler_idle_minutes=5,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_LabLimitedPreflight(),
                state_dir=state_dir,
            )

        payload = watchdog.tick()

        self.assertEqual(payload["preflight_status"], "healthy")
        self.assertEqual(payload["status"], "healthy")

    def test_watchdog_reports_retired_soak_proveout_status(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=12,
            watchdog_source_stale_hours=6,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            scheduler_idle_minutes=5,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_FakePreflight(),
                state_dir=state_dir,
            )

        payload = watchdog.tick()

        self.assertEqual(payload["status"], "healthy")
        self.assertEqual(payload["soak_proveout_status"], "retired")
        self.assertEqual(payload["soak_proveout_reason"], "LAB benchmarks were removed from the runtime path.")

    def test_watchdog_disables_soak_maintenance_when_lab_benchmarks_are_retired(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        stale_at = (datetime.now(timezone.utc) - timedelta(minutes=81)).isoformat()
        (state_dir / "latest_soak_campaign.json").write_text(
            json.dumps(
                {
                    "campaign_id": "c1",
                    "updated_at": stale_at,
                    "started_at": stale_at,
                    "ended_at": stale_at,
                    "overall_status": "pass",
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (state_dir / "latest_soak_proveout.json").write_text(
            json.dumps({"overall_status": "degraded", "reason": "window missing"}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=12,
            watchdog_source_stale_hours=6,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            scheduler_idle_minutes=0,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_FakePreflight(),
                state_dir=state_dir,
            )

        payload = watchdog.tick()

        self.assertFalse(payload["soak_maintenance_due"])
        self.assertEqual(payload["soak_maintenance_interval_minutes"], 0)
        self.assertIsNone(payload["soak_maintenance_next_due_at"])

    def test_watchdog_ignores_legacy_proveout_window_artifacts_when_retired(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        now = datetime(2026, 4, 6, 14, 50, tzinfo=timezone.utc)
        campaigns = [
            {
                "campaign_id": "c1",
                "updated_at": (now - timedelta(hours=1, minutes=14)).isoformat(),
                "started_at": (now - timedelta(hours=1, minutes=15)).isoformat(),
                "ended_at": (now - timedelta(hours=1, minutes=14)).isoformat(),
                "overall_status": "blocked",
            },
            {
                "campaign_id": "c2",
                "updated_at": (now - timedelta(hours=1, minutes=12)).isoformat(),
                "started_at": (now - timedelta(hours=1, minutes=13)).isoformat(),
                "ended_at": (now - timedelta(hours=1, minutes=12)).isoformat(),
                "overall_status": "pass",
            },
            {
                "campaign_id": "c3",
                "updated_at": (now - timedelta(minutes=2)).isoformat(),
                "started_at": (now - timedelta(minutes=3)).isoformat(),
                "ended_at": (now - timedelta(minutes=2)).isoformat(),
                "overall_status": "pass",
            },
            {
                "campaign_id": "c4",
                "updated_at": (now - timedelta(minutes=1)).isoformat(),
                "started_at": (now - timedelta(minutes=2)).isoformat(),
                "ended_at": (now - timedelta(minutes=1)).isoformat(),
                "overall_status": "pass",
            },
        ]
        (state_dir / "soak_campaign_history.jsonl").write_text(
            "\n".join(json.dumps(item, ensure_ascii=False) for item in campaigns) + "\n",
            encoding="utf-8",
        )
        (state_dir / "latest_soak_campaign.json").write_text(
            json.dumps(campaigns[-1], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (state_dir / "latest_soak_proveout.json").write_text(
            json.dumps(
                {"overall_status": "degraded", "reason": "window missing"},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=12,
            watchdog_source_stale_hours=6,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            scheduler_idle_minutes=0,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_FakePreflight(),
                state_dir=state_dir,
            )

        with patch.object(watchdog, "_utc_now", return_value=now):
            payload = watchdog.tick()

        self.assertFalse(payload["soak_maintenance_due"])
        self.assertEqual(payload["soak_maintenance_interval_minutes"], 0)
        self.assertIsNone(payload["soak_maintenance_next_due_at"])

    def test_watchdog_refreshes_daily_report_after_current_status_write(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"watchdog_reports_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        local_today = datetime.now().astimezone().date().isoformat()
        daily_path = outputs_dir / f"daily_runtime_summary_{local_today.replace('-', '')}.md"
        daily_path.parent.mkdir(parents=True, exist_ok=True)
        daily_path.write_text(
            "\n".join(
                [
                    "# Daily Runtime Summary",
                    "",
                    f"- Local date: `{local_today}`",
                    "- Watchdog status: `degraded`",
                    "- LAB benchmarks: `unknown`",
                ]
            ),
            encoding="utf-8",
        )
        (state_dir / "runtime_ops_reports.json").write_text(
            json.dumps(
                {
                    "latest_daily_report_path": str(daily_path),
                    "latest_daily_report_date_local": local_today,
                    "latest_daily_report_generated_at": "2026-04-10T00:00:00+00:00",
                }
            ),
            encoding="utf-8",
        )
        watchdog = RuntimeWatchdog(
            scheduler=_FakeScheduler(),
            autonomy_controller=_FakeController(),
            preflight_manager=_FakePreflight(),
            state_dir=state_dir,
        )
        watchdog.ops_reporter = RuntimeOpsReporter(state_dir=state_dir, outputs_dir=outputs_dir)
        payload = watchdog.tick()

        self.assertEqual(payload["status"], "healthy")
        content = daily_path.read_text(encoding="utf-8")
        self.assertIn("- Watchdog status: `healthy`", content)
        self.assertIn("- LAB benchmarks: `retired`", content)


class RuntimeWatchdogServiceDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_watchdog_maintenance_is_noop_when_lab_benchmarks_are_retired(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"watchdog_state_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)

        fake_settings = SimpleNamespace(
            state_dir=state_dir,
            outputs_dir=settings.outputs_dir,
            watchdog_interval_seconds=60,
            autonomy_stuck_minutes=20,
            watchdog_research_queue_warn_size=12,
            watchdog_source_stale_hours=6,
            soak_proveout_required_campaigns=4,
            soak_proveout_required_hours=4.0,
            soak_campaign_probe_count=2,
            scheduler_idle_minutes=0,
        )

        with patch("ecosystem.runtime.guardian.get_settings", return_value=fake_settings):
            watchdog = RuntimeWatchdog(
                scheduler=_FakeScheduler(),
                autonomy_controller=_FakeController(),
                preflight_manager=_FakePreflight(),
                state_dir=state_dir,
            )

        watchdog._soak_maintenance_task = asyncio.create_task(asyncio.sleep(0))
        await watchdog._run_soak_maintenance()
        self.assertIsNone(watchdog._soak_maintenance_task)


if __name__ == "__main__":
    unittest.main()
