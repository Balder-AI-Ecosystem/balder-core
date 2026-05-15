import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from ecosystem.runtime.kernel_coordination import publish_reasoning_coordination


class KernelCoordinationTests(unittest.TestCase):
    def test_publish_reasoning_coordination_updates_trace_and_emits_event(self) -> None:
        trace_updater = Mock()
        event_emitter = Mock()
        intent = SimpleNamespace(mode="plan", intent="architecture_planning")
        control = {"control_mode": "chat", "action": "answer"}
        self_query = SimpleNamespace(activated=True, query_type="docs", claim_label="verified_from_code")
        reasoning_escalation = {
            "should_escalate": True,
            "reason": "strategic_reasoning",
            "priority": "high",
            "target_role": "planner_reasoner",
            "advisory_only": True,
        }
        reasoning_advisory = {
            "used": True,
            "latency_ms": 321,
            "error": None,
            "advisory": {"summary": "Prefer kernel-first refactor."},
            "model": "reasoning-model",
        }

        publish_reasoning_coordination(
            flow_id="chat",
            message="uu tien nang cap kien truc nao truoc",
            session_id="session-1",
            turn_note={"last_mode": "plan", "open_loop": True},
            intent=intent,
            control=control,
            self_query=self_query,
            reasoning_escalation=reasoning_escalation,
            reasoning_advisory=reasoning_advisory,
            trace_updater=trace_updater,
            event_emitter=event_emitter,
        )

        trace_updater.assert_called_once()
        trace_payload = trace_updater.call_args.kwargs["metadata"]
        self.assertEqual(trace_payload["mode"], "plan")
        self.assertEqual(trace_payload["control_mode"], "chat")
        self.assertTrue(trace_payload["reasoning_would_escalate"])
        self.assertTrue(trace_payload["reasoning_advisory_used"])

        event_emitter.assert_called_once()
        self.assertEqual(event_emitter.call_args.args[0], "reasoning_escalation_scored")
        event_payload = event_emitter.call_args.args[1]
        self.assertEqual(event_payload["reasoning_target_role"], "planner_reasoner")
        self.assertTrue(event_payload["reasoning_advisory_used"])


if __name__ == "__main__":
    unittest.main()
