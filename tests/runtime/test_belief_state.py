from __future__ import annotations

import unittest
from types import SimpleNamespace

from ecosystem.kernel.intent import IntentDecision
from ecosystem.runtime.belief_reliability import belief_reliability
from ecosystem.runtime.belief_state import build_belief_summary


class BeliefStateTests(unittest.TestCase):
    def test_build_belief_summary_defaults_to_general_reasoning(self) -> None:
        summary = build_belief_summary(
            message="uu tien nang cap kien truc nao truoc",
            intent=IntentDecision(
                mode="plan",
                intent="architecture_planning",
                complexity="high",
                needs_knowledge=False,
                needs_execution=False,
                refined_query="uu tien nang cap kien truc nao truoc",
                answer_model="reasoning",
                confidence=0.82,
            ),
            control={"control_mode": "chat"},
            surface_decision=SimpleNamespace(action_surface="general"),
            reasoning_advisory={"used": False},
            self_query=SimpleNamespace(activated=False),
        )

        self.assertEqual(summary["task_type"], "general_reasoning")
        self.assertEqual(summary["primary_hypothesis"], "architecture_planning")
        self.assertEqual(summary["recommended_action"], "continue")
        self.assertEqual(summary["observations"][0]["reliability"], belief_reliability("route_surface"))
        self.assertEqual(summary["observations"][1]["reliability"], belief_reliability("intent_control"))
        self.assertEqual(summary["hypotheses"][0]["label"], "architecture_planning")
        self.assertEqual(summary["decision"]["reason"], "general_reasoning:architecture_planning")

    def test_build_belief_summary_marks_web_research_lane(self) -> None:
        summary = build_belief_summary(
            message="tim thong tin moi nhat tren web",
            intent=IntentDecision(
                mode="research",
                intent="web_lookup",
                complexity="medium",
                needs_knowledge=True,
                needs_execution=False,
                refined_query="tim thong tin moi nhat tren web",
                answer_model="reasoning",
                confidence=0.8,
            ),
            control={"control_mode": "chat"},
            surface_decision=SimpleNamespace(action_surface="web"),
            reasoning_advisory={"used": True, "advisory": {"summary": "need stronger source grounding"}},
            self_query=SimpleNamespace(activated=False),
        )

        self.assertEqual(summary["task_type"], "web_research")
        self.assertEqual(summary["primary_hypothesis"], "source_set_sufficient")
        self.assertEqual(summary["observations"][2]["source"], "reasoning_advisory")
        self.assertEqual(summary["observations"][2]["reliability"], belief_reliability("reasoning_advisory"))
        self.assertEqual(summary["decision"]["reason"], "web_research:need_more_fetch")
        self.assertEqual(summary["decision"]["recommended_action"], "fetch_more")
        self.assertEqual(summary["hypotheses"][0]["label"], "need_more_fetch")
        self.assertEqual(len(summary["hypotheses"]), 3)

    def test_build_belief_summary_marks_office_side_effect_lane(self) -> None:
        summary = build_belief_summary(
            message="gui email cho khach hang",
            intent=IntentDecision(
                mode="execute",
                intent="send_email",
                complexity="medium",
                needs_knowledge=False,
                needs_execution=True,
                refined_query="gui email cho khach hang",
                answer_model="reasoning",
                confidence=0.78,
            ),
            control={"control_mode": "critical"},
            surface_decision=SimpleNamespace(action_surface="office"),
            reasoning_advisory={"used": False},
            self_query=SimpleNamespace(activated=True, query_type="implementation_query"),
        )

        self.assertEqual(summary["task_type"], "office_side_effect")
        self.assertEqual(summary["primary_hypothesis"], "payload_complete")
        self.assertEqual(summary["recommended_action"], "ask_confirm")
        self.assertEqual(summary["observations"][2]["source"], "self_query")
        self.assertEqual(summary["observations"][2]["reliability"], belief_reliability("self_query"))
        self.assertEqual(summary["decision"]["recommended_action"], "ask_confirm")
        self.assertEqual(summary["hypotheses"][0]["label"], "payload_complete")

    def test_build_belief_summary_marks_lab_lane_from_control_mode(self) -> None:
        summary = build_belief_summary(
            message="chay test crawler trong LAB",
            intent=IntentDecision(
                mode="research",
                intent="lab_test",
                complexity="medium",
                needs_knowledge=False,
                needs_execution=True,
                refined_query="chay test crawler trong LAB",
                answer_model="reasoning",
                confidence=0.84,
            ),
            control={"control_mode": "experiment"},
            surface_decision=SimpleNamespace(action_surface="general"),
            reasoning_advisory={"used": False},
            self_query=SimpleNamespace(activated=False),
        )

        self.assertEqual(summary["task_type"], "lab")
        self.assertEqual(summary["primary_hypothesis"], "environment_ready")
        self.assertEqual(summary["recommended_action"], "continue")
        self.assertEqual(summary["decision"]["reason"], "lab:environment_ready")
        self.assertEqual(summary["hypotheses"][0]["label"], "environment_ready")

    def test_build_belief_summary_marks_blocked_lab_runtime_as_fail_closed(self) -> None:
        summary = build_belief_summary(
            message="chay test crawler trong LAB",
            intent=IntentDecision(
                mode="execute",
                intent="lab_runtime_blocked",
                complexity="low",
                needs_knowledge=False,
                needs_execution=False,
                refined_query="chay test crawler trong LAB",
                answer_model="route_envelope",
                confidence=0.9,
            ),
            control={"control_mode": "chat"},
            surface_decision=SimpleNamespace(action_surface="lab"),
            reasoning_advisory={"used": False},
            self_query=SimpleNamespace(activated=False),
            extra_observations=[
                {
                    "source": "lab_runtime",
                    "kind": "runtime_status",
                    "reliability": belief_reliability("lab_runtime"),
                    "summary": "lab_runtime status=blocked writable_lab_ready=False effective_mode=docker reason=docker access denied",
                }
            ],
        )

        self.assertEqual(summary["task_type"], "lab")
        self.assertEqual(summary["decision"]["recommended_action"], "fail_closed")
        self.assertEqual(summary["recommended_action"], "fail_closed")
        self.assertEqual(summary["observations"][-1]["source"], "lab_runtime")
        self.assertEqual(summary["observations"][-1]["reliability"], belief_reliability("lab_runtime"))


if __name__ == "__main__":
    unittest.main()