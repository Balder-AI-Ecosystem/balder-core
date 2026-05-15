import shutil
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_lifecycle import VerificationCheck
from ecosystem.runtime.task_lifecycle import AutonomyTaskQueue


class AutonomyTaskQueueTests(unittest.TestCase):
    def test_enqueue_skips_duplicate_active_task_by_idempotency_key(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"task_lifecycle_{uuid.uuid4().hex}"
        try:
            queue = AutonomyTaskQueue(state_dir=state_dir)

            first = queue.enqueue(goal="repair pipeline", owner_agent="planner", allowed_paths=["scripts"])
            second = queue.enqueue(goal="repair pipeline", owner_agent="planner", allowed_paths=["scripts"])

            self.assertEqual(first.task_id, second.task_id)
            self.assertEqual(len(queue.list_records()), 1)
            self.assertTrue((state_dir / "autonomy_task_history.jsonl").exists())
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_complete_requires_verification_checks(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"task_lifecycle_{uuid.uuid4().hex}"
        try:
            queue = AutonomyTaskQueue(state_dir=state_dir)
            task = queue.enqueue(goal="write report", owner_agent="planner")

            with self.assertRaises(ValueError):
                queue.complete(task.task_id, verification_checks=[])
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_transition_rejects_unknown_status(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"task_lifecycle_{uuid.uuid4().hex}"
        try:
            queue = AutonomyTaskQueue(state_dir=state_dir)
            task = queue.enqueue(goal="triage issue", owner_agent="planner")

            with self.assertRaises(ValueError):
                queue.transition(task.task_id, "unknown_status")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_complete_removes_task_from_active_queue_and_records_history(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"task_lifecycle_{uuid.uuid4().hex}"
        try:
            queue = AutonomyTaskQueue(state_dir=state_dir)
            task = queue.enqueue(goal="write report", owner_agent="planner")

            completed = queue.complete(
                task.task_id,
                verification_checks=[
                    VerificationCheck(name="artifact_exists", status="pass", detail="report exists"),
                ],
                output_artifacts={"report": "runtime/outputs/report.md"},
            )

            self.assertEqual(completed.status, "completed")
            self.assertEqual(completed.verification_status, "pass")
            self.assertEqual(queue.list_records(), [])
            history = (state_dir / "autonomy_task_history.jsonl").read_text(encoding="utf-8")
            self.assertIn('"event": "completed"', history)
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_fail_records_failure_category(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"task_lifecycle_{uuid.uuid4().hex}"
        try:
            queue = AutonomyTaskQueue(state_dir=state_dir)
            task = queue.enqueue(goal="run docker task", owner_agent="executor")

            failed = queue.fail(task.task_id, message="Docker daemon unavailable")

            self.assertEqual(failed.status, "failed")
            self.assertEqual(failed.failure_category, "sandbox_unavailable")
            self.assertEqual(queue.list_records(), [])
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
