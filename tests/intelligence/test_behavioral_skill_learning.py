from __future__ import annotations

import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.skills import BehavioralSkillDocument, BehavioralSkillLibrary, BehavioralSkillQualityGate


class BehavioralSkillLearningTests(unittest.TestCase):
    def make_library(self) -> BehavioralSkillLibrary:
        root = Path("runtime") / "tmp" / "behavioral_skill_tests" / uuid.uuid4().hex
        docs = root / "docs"
        index = root / "behavioral_skill_index.json"
        docs.mkdir(parents=True, exist_ok=False)
        self.addCleanup(lambda: shutil.rmtree(root, ignore_errors=True))
        return BehavioralSkillLibrary(root=docs, index_path=index)

    def test_successful_task_creates_behavioral_skill_document(self) -> None:
        library = self.make_library()

        document, decision = library.create_from_successful_task(
            task_id="task-123",
            trace_id="trace-123",
            title="Browser file upload workflow",
            trigger="When a browser task needs to upload a PDF under an allowed workspace root",
            context="The browser adapter already has a file policy and must ask for confirmation.",
            steps=[
                "Resolve the file path under allowed roots.",
                "Check extension and size policy.",
                "Ask for confirmation before the upload action.",
            ],
            evidence=["tests/test_browser_agent_file_policy.py passed", "runtime preflight healthy"],
            failure_modes=["File is outside allowed root", "User does not confirm upload"],
            transcript={"status": "completed", "success": True, "outcome": "pass"},
            tags=["browser", "file-policy"],
        )

        self.assertTrue(decision.allowed)
        self.assertIsNotNone(document)
        assert document is not None
        self.assertTrue((library.root / f"{document.skill_id}.md").exists())
        self.assertIn("Trigger", (library.root / f"{document.skill_id}.md").read_text(encoding="utf-8"))

    def test_quality_gate_blocks_sensitive_transcript(self) -> None:
        gate = BehavioralSkillQualityGate()
        document = BehavioralSkillDocument(
            skill_id="behavioral.secret-test",
            title="Secret test",
            trigger="Run task",
            context="Context",
            steps=["Do a thing"],
            evidence=["Test passed"],
            failure_modes=["Input changed"],
            rollback_retire_rule="Retire on failure.",
            source_task_id="task-secret",
        )

        decision = gate.evaluate(
            {"status": "completed", "success": True, "outcome": "pass", "api_key": "secret-value"},
            document,
        )

        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "quality_gate_failed")
        self.assertTrue(any(issue.startswith("sensitive_data_detected") for issue in decision.issues))

    def test_retrieve_returns_skill_source_and_evidence_for_trace(self) -> None:
        library = self.make_library()
        document, decision = library.create_from_successful_task(
            task_id="task-browser-upload",
            title="Browser upload confirmation",
            trigger="browser upload pdf confirmation allowed root",
            context="Use Playwright adapter upload_file with file policy.",
            steps=["Evaluate file policy", "Return awaiting_confirmation", "Upload after confirmation"],
            evidence=["20 targeted tests passed"],
            transcript={"status": "completed", "success": True},
        )
        self.assertTrue(decision.allowed)
        self.assertIsNotNone(document)

        hits = library.retrieve("upload a pdf in browser with confirmation", top_k=1)

        self.assertEqual(len(hits), 1)
        trace_decision = hits[0].to_trace_decision()
        self.assertEqual(trace_decision["source"], "behavioral_skill_library")
        self.assertEqual(trace_decision["skill_id"], document.skill_id)
        self.assertIn("20 targeted tests passed", trace_decision["evidence"])
        self.assertIn("Evaluate file policy", trace_decision["applied_steps"])

    def test_cleanup_merges_duplicate_trigger_and_retains_index(self) -> None:
        library = self.make_library()
        for task_id in ("task-a", "task-b"):
            document, decision = library.create_from_successful_task(
                task_id=task_id,
                title=f"Duplicate {task_id}",
                trigger="repeatable browser upload confirmation workflow",
                context="Same trigger should consolidate.",
                steps=["Check policy", "Ask confirmation"],
                evidence=["Regression passed"],
                transcript={"status": "completed", "success": True},
            )
            self.assertTrue(decision.allowed)
            self.assertIsNotNone(document)

        report = library.cleanup(max_active=10)
        active_hits = library.retrieve("repeatable browser upload confirmation workflow", top_k=10)

        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["active_count"], 1)
        self.assertEqual(len(active_hits), 1)
        self.assertEqual(len(report["retired_or_merged"]), 1)


if __name__ == "__main__":
    unittest.main()
