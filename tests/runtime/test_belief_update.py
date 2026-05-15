from __future__ import annotations

import unittest

from ecosystem.runtime.belief_update import update_belief_state


class BeliefUpdateTests(unittest.TestCase):
    def test_update_belief_state_normalizes_general_scores(self) -> None:
        result = update_belief_state(
            task_type="general_reasoning",
            primary_hypothesis="architecture_planning",
            observations=[
                {"source": "intent_control", "reliability": 0.8, "summary": "intent=architecture_planning"},
                {"source": "self_query", "reliability": 0.6, "summary": "implementation_query"},
            ],
            base_confidence=0.62,
            recommended_action="continue",
        )

        beliefs = result["hypotheses"]
        self.assertEqual(len(beliefs), 3)
        self.assertAlmostEqual(sum(item["belief"] for item in beliefs), 1.0, places=2)
        self.assertEqual(beliefs[0]["label"], "architecture_planning")
        self.assertEqual(result["decision"]["recommended_action"], "continue")
        self.assertEqual(result["decision"]["reason"], "general_reasoning:architecture_planning")

    def test_update_belief_state_prefers_need_more_fetch_for_web_grounding_gap(self) -> None:
        result = update_belief_state(
            task_type="web_research",
            primary_hypothesis="source_set_sufficient",
            observations=[
                {"source": "route_surface", "reliability": 0.85, "summary": "surface=web"},
                {"source": "reasoning_advisory", "reliability": 0.4, "summary": "need stronger source grounding"},
            ],
            base_confidence=0.78,
            recommended_action="continue",
        )

        labels = [item["label"] for item in result["hypotheses"]]
        self.assertIn("need_more_fetch", labels)
        self.assertAlmostEqual(sum(item["belief"] for item in result["hypotheses"]), 1.0, places=2)
        self.assertGreaterEqual(result["decision"]["confidence"], 0.78)
        self.assertEqual(result["decision"]["recommended_action"], "fetch_more")

    def test_update_belief_state_prefers_need_more_fetch_for_empty_web_search_result(self) -> None:
        result = update_belief_state(
            task_type="web_research",
            primary_hypothesis="source_set_sufficient",
            observations=[
                {"source": "route_surface", "reliability": 0.85, "summary": "surface=web"},
                {
                    "source": "web_search",
                    "reliability": 0.8,
                    "summary": "web_search status=completed article_count=0 primary_url=https://example.com",
                },
            ],
            base_confidence=0.78,
            recommended_action="continue",
        )

        self.assertEqual(result["hypotheses"][0]["label"], "need_more_fetch")
        self.assertEqual(result["decision"]["recommended_action"], "fetch_more")

    def test_update_belief_state_uses_richer_web_pipeline_signal(self) -> None:
        result = update_belief_state(
            task_type="web_research",
            primary_hypothesis="source_set_sufficient",
            observations=[
                {"source": "route_surface", "reliability": 0.85, "summary": "surface=web"},
                {
                    "source": "web_search",
                    "reliability": 0.8,
                    "summary": (
                        "web_search search_status=completed crawler_status=completed article_status=completed "
                        "article_count=3 headline_count=3 source_count=2 extracted_article_count=3 article_content_chars=1800 has_crawl_signal=true"
                    ),
                },
                {
                    "source": "grounding_contract",
                    "reliability": 0.7,
                    "summary": "mode=grounded confidence=0.88 confidence_bucket=high primary_lane=tool",
                },
            ],
            base_confidence=0.78,
            recommended_action="continue",
        )

        self.assertEqual(result["decision"]["recommended_action"], "continue")
        self.assertEqual(result["hypotheses"][0]["label"], "source_set_sufficient")

    def test_update_belief_state_boosts_confirmation_for_office_side_effect(self) -> None:
        result = update_belief_state(
            task_type="office_side_effect",
            primary_hypothesis="payload_complete",
            observations=[
                {"source": "intent_control", "reliability": 0.8, "summary": "control=critical"},
                {"source": "self_query", "reliability": 0.6, "summary": "implementation_query"},
            ],
            base_confidence=0.78,
            recommended_action="ask_confirm",
        )

        labels = [item["label"] for item in result["hypotheses"]]
        self.assertEqual(labels[0], "payload_complete")
        self.assertIn("confirmation_sufficient", labels)
        self.assertEqual(result["decision"]["recommended_action"], "ask_confirm")

    def test_update_belief_state_uses_office_action_observation(self) -> None:
        result = update_belief_state(
            task_type="office_side_effect",
            primary_hypothesis="payload_complete",
            observations=[
                {"source": "intent_control", "reliability": 0.8, "summary": "control=critical"},
                {
                    "source": "office_action",
                    "reliability": 0.9,
                    "summary": "status=needs_confirmation mode=send_preview payload_ready=true pending=true recipient=client@example.com subject=follow-up summary=unknown attendee_count=0",
                },
            ],
            base_confidence=0.78,
            recommended_action="ask_confirm",
        )

        self.assertEqual(result["hypotheses"][0]["label"], "payload_complete")
        labels = [item["label"] for item in result["hypotheses"]]
        self.assertIn("confirmation_sufficient", labels)
        self.assertEqual(result["decision"]["recommended_action"], "ask_confirm")

    def test_update_belief_state_boosts_lab_environment_readiness(self) -> None:
        result = update_belief_state(
            task_type="lab",
            primary_hypothesis="environment_ready",
            observations=[
                {"source": "route_surface", "reliability": 0.85, "summary": "surface=lab"},
                {"source": "intent_control", "reliability": 0.8, "summary": "control=experiment"},
            ],
            base_confidence=0.78,
            recommended_action="continue",
        )

        self.assertEqual(result["hypotheses"][0]["label"], "environment_ready")
        self.assertEqual(result["decision"]["reason"], "lab:environment_ready")
        self.assertEqual(result["decision"]["recommended_action"], "continue")

    def test_update_belief_state_marks_blocked_lab_observation_as_fail_closed(self) -> None:
        result = update_belief_state(
            task_type="lab",
            primary_hypothesis="environment_ready",
            observations=[
                {"source": "route_surface", "reliability": 0.85, "summary": "surface=lab"},
                {"source": "intent_control", "reliability": 0.8, "summary": "intent=lab_runtime_blocked mode=execute control=chat"},
            ],
            base_confidence=0.78,
            recommended_action="continue",
        )

        self.assertEqual(result["decision"]["recommended_action"], "fail_closed")
        self.assertEqual(result["decision"]["reason"], "lab:environment_ready")

    def test_update_belief_state_uses_lab_execution_reliability_signal(self) -> None:
        result = update_belief_state(
            task_type="lab",
            primary_hypothesis="environment_ready",
            observations=[
                {"source": "route_surface", "reliability": 0.85, "summary": "surface=lab"},
                {
                    "source": "lab_execution",
                    "reliability": 0.8,
                    "summary": (
                        "content_status=completed grounding_mode=grounded grounding_confidence=0.91 "
                        "grounding_confidence_bucket=high knowledge_hits=2 graph_inference=true"
                    ),
                },
            ],
            base_confidence=0.78,
            recommended_action="continue",
        )

        labels = [item["label"] for item in result["hypotheses"]]
        self.assertIn("experiment_result_reliable", labels)
        self.assertEqual(result["decision"]["recommended_action"], "continue")


if __name__ == "__main__":
    unittest.main()