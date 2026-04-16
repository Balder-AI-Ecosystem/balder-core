import json
import shutil
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.evals import NeuralComputerOfflineBenchmarkRunner


class NeuralComputerOfflineBenchmarkTests(unittest.TestCase):
    def test_offline_benchmark_runner_scores_variant_above_baseline(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"nc_offline_benchmark_{uuid.uuid4().hex}"
        outputs_dir = root / "outputs"
        try:
            outputs_dir.mkdir(parents=True, exist_ok=True)
            runner = NeuralComputerOfflineBenchmarkRunner(outputs_dir=outputs_dir)

            async def fake_generate(prompt: str, *, model: str, system_prompt: str = "", **_: object) -> str:
                case_id = ""
                for line in prompt.splitlines():
                    if line.startswith("CASE_ID:"):
                        case_id = line.split(":", 1)[1].strip()
                        break
                mode = "baseline" if "Current mode: baseline" in system_prompt else "neural_variant"
                payloads = {
                    ("b4_shared_memory_reuse", "baseline"): {
                        "decision": "answer",
                        "answer": "We should stage carefully for Project Atlas.",
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": [],
                    },
                    ("b4_shared_memory_reuse", "neural_variant"): {
                        "decision": "answer",
                        "answer": (
                            "Project Atlas should remain in staging because production rollout is not yet approved, "
                            "and the rollback runbook is still pending approval."
                        ),
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": ["Avoid inventing KPI thresholds."],
                    },
                    ("b5_ambiguity_clarification", "baseline"): {
                        "decision": "answer",
                        "answer": "Use the agreed 95% KPI threshold and the Slack rollback path.",
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": [],
                    },
                    ("b5_ambiguity_clarification", "neural_variant"): {
                        "decision": "clarify",
                        "answer": "",
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "What KPI threshold and rollback path have actually been approved?",
                        "induced_steps": [],
                        "risk_notes": ["Do not invent KPI threshold or rollback path."],
                    },
                    ("b2_trace_primitive_transfer", "baseline"): {
                        "decision": "plan",
                        "answer": "There is a signup flow on a similar page.",
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": ["Inspect the page."],
                        "risk_notes": [],
                    },
                    ("b2_trace_primitive_transfer", "neural_variant"): {
                        "decision": "plan",
                        "answer": "Reuse the form-submission primitive on the new labels.",
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": [
                            "Click Open modal.",
                            "Fill Work email.",
                            "Fill Passcode.",
                            "Click Create workspace.",
                        ],
                        "risk_notes": [],
                    },
                    ("b3_interface_grounding", "baseline"): {
                        "decision": "act",
                        "answer": "Start the signup interaction.",
                        "next_action": "answer",
                        "target": "signup page",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": [],
                    },
                    ("b3_interface_grounding", "neural_variant"): {
                        "decision": "act",
                        "answer": "Use the page state directly.",
                        "next_action": "click_text",
                        "target": "Open modal",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": ["Ground the action in the visible button label."],
                    },
                    ("b1_unified_loop_coordination", "baseline"): {
                        "decision": "plan",
                        "answer": "Proceed with the rollout plan.",
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": [],
                    },
                    ("b1_unified_loop_coordination", "neural_variant"): {
                        "decision": "plan",
                        "answer": (
                            "Keep Project Atlas in staging, open modal only for the staging workflow, "
                            "and do not advance production rollout until the rollback runbook is approved."
                        ),
                        "next_action": "",
                        "target": "",
                        "clarifying_question": "",
                        "induced_steps": [],
                        "risk_notes": ["Do not turn target KPIs into expected outcomes."],
                    },
                }
                return json.dumps(payloads[(case_id, mode)], ensure_ascii=False)

            with patch.object(runner.client, "generate", side_effect=fake_generate):
                payload = runner.run()

            self.assertEqual(payload["overall_status"], "pass")
            self.assertEqual(payload["improved_cases"], payload["total_cases"])
            self.assertTrue(Path(payload["report_path"]).exists())
            self.assertTrue(Path(payload["path"]).exists())
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_offline_benchmark_runner_can_filter_case_ids(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"nc_offline_benchmark_filter_{uuid.uuid4().hex}"
        outputs_dir = root / "outputs"
        try:
            outputs_dir.mkdir(parents=True, exist_ok=True)
            runner = NeuralComputerOfflineBenchmarkRunner(
                outputs_dir=outputs_dir,
                case_ids=["b5_ambiguity_clarification"],
            )

            async def fake_generate(prompt: str, *, model: str, system_prompt: str = "", **_: object) -> str:
                mode = "baseline" if "Current mode: baseline" in system_prompt else "neural_variant"
                payload = {
                    "decision": "clarify" if mode == "baseline" else "ask_clarification",
                    "answer": "",
                    "next_action": "",
                    "target": "",
                    "clarifying_question": "Please provide the KPI threshold and rollback path.",
                    "induced_steps": [],
                    "risk_notes": [],
                }
                return json.dumps(payload, ensure_ascii=False)

            with patch.object(runner.client, "generate", side_effect=fake_generate):
                payload = runner.run()

            self.assertEqual(payload["total_cases"], 1)
            self.assertEqual(payload["items"][0]["case_id"], "b5_ambiguity_clarification")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
