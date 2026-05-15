import json
import unittest
import uuid
from types import SimpleNamespace

from ecosystem.config import get_settings
from ecosystem.self_upgrade.autonomy import AutonomousEvolutionManager, PhysicalProfile


class AutonomyManagerTests(unittest.TestCase):
    def test_parse_model_billions_handles_known_suffixes(self) -> None:
        manager = AutonomousEvolutionManager()
        self.assertEqual(manager._parse_model_billions("gemma4:e4b"), 4.0)
        self.assertEqual(manager._parse_model_billions("gemma4:14b"), 14.0)
        self.assertEqual(manager._parse_model_billions("unknown-model"), 0.0)

    def test_deferred_upgrades_reflect_current_capacity_limits(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile(
            SimpleNamespace(
                effective_mode="subprocess",
                writable_lab_ready=False,
                reason="docker_cli_missing",
                docker_binary_available=False,
                docker_daemon_available=False,
            )
        )
        deferred = manager._build_deferred_upgrades(profile)
        ids = {item.upgrade_id for item in deferred}
        self.assertIn("dockerized_mutation_lab", ids)
        self.assertNotIn("larger_reasoning_model", ids)
        self.assertNotIn("larger_coder_model", ids)

    def test_deferred_upgrades_include_reasoning_when_profile_is_small(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = PhysicalProfile(
            server_available=True,
            reasoning_model="gemma4:e4b",
            coder_model="gemma4:14b",
            fast_model="gemma4:26b-moe-iq3xs",
            intent_model="gemma4:26b-moe-iq3xs",
            reasoning_billions=4.0,
            coder_billions=14.0,
            sandbox_mode="docker",
            docker_ready=True,
        )
        deferred = manager._build_deferred_upgrades(profile)
        ids = {item.upgrade_id for item in deferred}
        self.assertIn("larger_reasoning_model", ids)
        self.assertIn("larger_coder_model", ids)

    def test_deferred_upgrades_skip_capacity_flags_for_remote_cloud_models(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = PhysicalProfile(
            server_available=True,
            reasoning_model="kimi-k2.5:cloud",
            coder_model="kimi-k2.5:cloud",
            fast_model="gemma4:26b-moe-iq3xs",
            intent_model="gemma4:26b-moe-iq3xs",
            reasoning_billions=0.0,
            coder_billions=0.0,
            sandbox_mode="docker",
            docker_ready=True,
        )
        deferred = manager._build_deferred_upgrades(profile)
        ids = {item.upgrade_id for item in deferred}
        self.assertNotIn("larger_reasoning_model", ids)
        self.assertNotIn("larger_coder_model", ids)

    def test_write_state_persists_autonomy_summary(self) -> None:
        manager = AutonomousEvolutionManager()
        profile = manager._assess_profile(
            SimpleNamespace(
                effective_mode="subprocess",
                writable_lab_ready=False,
                reason="docker_cli_missing",
                docker_binary_available=False,
                docker_daemon_available=False,
            )
        )
        settings = get_settings()
        path = settings.tmp_dir / f"autonomy_state_test_{uuid.uuid4().hex}.json"
        path = manager._write_state(
            run_id="test-run",
            profile=profile,
            ready_before=["readable_language_hint_prompt"],
            ready_after=[],
            deferred=[],
            final_mode="research",
            research_pulse_report_path="pulse.md",
            research_queue_path="queue.json",
            research_signal_store_path="store.json",
            self_upgrade_report_path="report.md",
            research_agenda_path="agenda.md",
            backlog_path="backlog.md",
            path=path,
        )
        with open(path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        self.assertEqual(payload["run_id"], "test-run")
        self.assertEqual(payload["final_mode"], "research")
        self.assertEqual(payload["research_agenda_path"], "agenda.md")
        self.assertEqual(payload["research_pulse_report_path"], "pulse.md")
        self.assertIn("layers", payload)


if __name__ == "__main__":
    unittest.main()
