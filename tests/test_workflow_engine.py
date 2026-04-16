import shutil
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_lifecycle import VerificationCheck
from ecosystem.runtime.task_lifecycle import AutonomyTaskQueue
from ecosystem.runtime.workflow_engine import AutonomyWorkflowEngine


class AutonomyWorkflowEngineTests(unittest.TestCase):
    def test_create_workflow_marks_dependency_free_step_ready(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"workflow_engine_{uuid.uuid4().hex}"
        try:
            engine = AutonomyWorkflowEngine(state_dir=state_dir)

            workflow = engine.create_workflow(
                goal="ship browser lane",
                owner_agent="planner",
                steps=[
                    {"step_id": "step-1", "goal": "Draft workflow contract"},
                    {"step_id": "step-2", "goal": "Implement runtime wiring", "depends_on": ["step-1"]},
                ],
            )

            self.assertEqual(workflow.status, "queued")
            self.assertEqual(workflow.steps[0].status, "ready")
            self.assertEqual(workflow.steps[1].status, "queued")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_start_step_enqueues_backing_task_and_marks_workflow_running(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"workflow_engine_{uuid.uuid4().hex}"
        try:
            task_queue = AutonomyTaskQueue(state_dir=state_dir)
            engine = AutonomyWorkflowEngine(state_dir=state_dir, task_queue=task_queue)
            workflow = engine.create_workflow(
                goal="ship workflow engine",
                owner_agent="planner",
                steps=[{"step_id": "step-1", "goal": "Create workflow state machine"}],
            )

            started = engine.start_step(workflow.workflow_id, step_id="step-1")

            self.assertEqual(started.status, "running")
            self.assertEqual(started.current_step_id, "step-1")
            self.assertEqual(started.steps[0].status, "planning")
            self.assertIsNotNone(started.steps[0].task_id)
            tasks = task_queue.list_records()
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0].status, "planning")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_cannot_start_waiting_step_before_dependency_is_completed(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"workflow_engine_{uuid.uuid4().hex}"
        try:
            engine = AutonomyWorkflowEngine(state_dir=state_dir)
            workflow = engine.create_workflow(
                goal="ship workflow engine",
                owner_agent="planner",
                steps=[
                    {"step_id": "step-1", "goal": "Create workflow state machine"},
                    {"step_id": "step-2", "goal": "Add API endpoints", "depends_on": ["step-1"]},
                ],
            )

            with self.assertRaises(ValueError):
                engine.start_step(workflow.workflow_id, step_id="step-2")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_complete_step_unlocks_next_step_and_finishes_workflow(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"workflow_engine_{uuid.uuid4().hex}"
        try:
            task_queue = AutonomyTaskQueue(state_dir=state_dir)
            engine = AutonomyWorkflowEngine(state_dir=state_dir, task_queue=task_queue)
            workflow = engine.create_workflow(
                goal="ship workflow engine",
                owner_agent="planner",
                steps=[
                    {"step_id": "step-1", "goal": "Create workflow state machine"},
                    {"step_id": "step-2", "goal": "Expose workflow API", "depends_on": ["step-1"]},
                ],
            )

            engine.start_step(workflow.workflow_id, step_id="step-1")
            after_first = engine.complete_step(
                workflow.workflow_id,
                "step-1",
                verification_checks=[VerificationCheck(name="state_written", status="pass", detail="queue exists")],
                output_artifacts={"queue": "runtime/state/autonomy_workflow_queue.json"},
            )

            self.assertEqual(after_first.status, "running")
            self.assertEqual(after_first.steps[0].status, "completed")
            self.assertEqual(after_first.steps[1].status, "ready")
            self.assertEqual(task_queue.list_records(), [])

            engine.start_step(workflow.workflow_id, step_id="step-2")
            finished = engine.complete_step(
                workflow.workflow_id,
                "step-2",
                verification_checks=[VerificationCheck(name="api_ready", status="pass", detail="routes exported")],
                output_artifacts={"api": "apps/api.py"},
            )

            self.assertEqual(finished.status, "completed")
            self.assertEqual(engine.list_records(), [])
            persisted = engine.get_workflow(workflow.workflow_id)
            assert persisted is not None
            self.assertEqual(persisted.status, "completed")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_fail_step_marks_workflow_failed(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"workflow_engine_{uuid.uuid4().hex}"
        try:
            task_queue = AutonomyTaskQueue(state_dir=state_dir)
            engine = AutonomyWorkflowEngine(state_dir=state_dir, task_queue=task_queue)
            workflow = engine.create_workflow(
                goal="ship workflow engine",
                owner_agent="planner",
                steps=[{"step_id": "step-1", "goal": "Run migration"}],
            )

            engine.start_step(workflow.workflow_id, step_id="step-1")
            failed = engine.fail_step(
                workflow.workflow_id,
                "step-1",
                message="Docker daemon unavailable",
                error="daemon offline",
            )

            self.assertEqual(failed.status, "failed")
            self.assertEqual(failed.steps[0].failure_category, "sandbox_unavailable")
            self.assertEqual(engine.list_records(), [])
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
