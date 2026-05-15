import unittest

from ecosystem.domains.action_router import TurnRoutingSnapshot, TurnSurfaceDecision
from ecosystem.domains.action_router.routing_taxonomy import ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE


class TurnRoutingSnapshotTests(unittest.TestCase):
    def test_from_surface_copies_metadata(self) -> None:
        decision = TurnSurfaceDecision(
            turn_kind="action",
            action_surface="web",
            routing_source="web_router",
            matched=True,
            balder_route_plan={
                "intent_class": "PERFORM_ACTION",
                "capability_group": "web.search",
                "endpoint": "web.search.news",
                "router_phases": "intent_capability_endpoint_auto_serializer",
            },
        )
        snap = TurnRoutingSnapshot.from_surface(decision)
        self.assertEqual(snap.surface, "web")
        self.assertEqual(snap.turn_kind, "action")
        self.assertEqual(snap.routing_source, "web_router")
        self.assertEqual(snap.web_navigation_status, "not_applicable")
        self.assertEqual(snap.balder_route_plan["endpoint"], "web.search.news")
        self.assertEqual(snap.router_phases, "intent_capability_endpoint_auto_serializer")

    def test_mark_web_navigation_missed_sets_taxonomy_fields(self) -> None:
        snap = TurnRoutingSnapshot(surface="web")
        snap.mark_web_navigation_missed("test_reason")
        d = snap.to_result_dict()
        self.assertTrue(snap.web_navigation_attempted)
        self.assertEqual(snap.web_navigation_status, "missed")
        self.assertEqual(d["web_navigation_miss_reason"], "test_reason")
        self.assertEqual(d["ambiguous_state"], "matched_but_unexecutable")
        self.assertEqual(d["routing_outcome_code"], ROUTING_OUTCOME_MATCHED_BUT_UNEXECUTABLE)

    def test_to_metadata_nested_under_turn_routing(self) -> None:
        snap = TurnRoutingSnapshot(surface="web")
        snap.mark_web_navigation_missed()
        meta = snap.to_metadata()
        self.assertIn("turn_routing", meta)
        self.assertEqual(meta["turn_routing"]["web_navigation_status"], "missed")

    def test_apply_score_bundle_copies_feature_mask_and_components(self) -> None:
        snap = TurnRoutingSnapshot(surface="office")
        snap.apply_score_bundle(
            chosen_surface="office",
            bundle={
                "scores": {"office": 106.0, "web": 86.0, "desktop": 72.0, "chat": 12.0, "lab": 0.0},
                "score_components": {
                    "office": {"office_match": 100.0, "entry_bias": 6.0},
                    "web": {"web_match_preferred": 80.0, "entry_bias": 6.0},
                },
                "feature_flags": {"office_matched": True, "web_matched": True, "desktop_matched": True},
                "feature_mask": 88,
                "top_surface": "office",
                "runner_up_surface": "web",
                "runner_up_score": 86.0,
            },
        )
        self.assertEqual(snap.feature_mask, 88)
        self.assertTrue(snap.feature_flags["office_matched"])
        self.assertIn("office_match", snap.score_components["office"])


if __name__ == "__main__":
    unittest.main()
