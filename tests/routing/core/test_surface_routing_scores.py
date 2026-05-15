import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.domains.action_router.surface_routing_scores import (
    compute_surface_routing_scores,
    score_chosen_conflict,
)


class SurfaceRoutingScoresTests(unittest.TestCase):
    def test_compute_returns_scores_and_signals(self) -> None:
        settings = SimpleNamespace(state_dir="/nonexistent-state-for-test")
        mem = SimpleNamespace()
        with patch(
            "ecosystem.domains.action_router.surface_routing_scores.plan_desktop_route",
            return_value=SimpleNamespace(plan=SimpleNamespace(matched=False)),
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.matches_web_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.matches_office_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.lookup_router_surface_override",
            return_value=None,
        ):
            bundle = compute_surface_routing_scores(
                "hello",
                settings=settings,
                prior_turns=[],
                navigation_memory=mem,
                is_confirmation_only=lambda _m: False,
                desktop_pending_reply=False,
                turn_note={},
                session_id=None,
                mode_override="auto",
            )
        self.assertIn("scores", bundle)
        self.assertIn("chat", bundle["scores"])
        self.assertIn("signals", bundle)
        self.assertIn("feature_mask", bundle)
        self.assertIn("feature_flags", bundle)
        self.assertIn("score_components", bundle)

    def test_feature_mask_and_components_capture_office_plus_web_conflict(self) -> None:
        settings = SimpleNamespace(state_dir="/nonexistent-state-for-test")
        mem = SimpleNamespace()
        with patch(
            "ecosystem.domains.action_router.surface_routing_scores.plan_desktop_route",
            return_value=SimpleNamespace(plan=SimpleNamespace(matched=True)),
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.matches_web_turn",
            return_value=True,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.matches_office_turn",
            return_value=True,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.lookup_router_surface_override",
            return_value=None,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.classify_entry_module",
            return_value=SimpleNamespace(entry_module="office"),
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.apply_history_bias_to_entry",
            side_effect=lambda entry, *_args, **_kwargs: entry,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores._prefer_web_surface",
            return_value=True,
        ):
            bundle = compute_surface_routing_scores(
                "mo gmail roi click nut tiep tren trang web",
                settings=settings,
                prior_turns=[],
                navigation_memory=mem,
                is_confirmation_only=lambda _m: False,
                desktop_pending_reply=False,
                turn_note={},
                session_id=None,
                mode_override="auto",
            )

        self.assertEqual(bundle["top_surface"], "office")
        self.assertEqual(bundle["runner_up_surface"], "web")
        self.assertGreater(bundle["feature_mask"], 0)
        self.assertTrue(bundle["feature_flags"]["office_matched"])
        self.assertTrue(bundle["feature_flags"]["web_matched"])
        self.assertIn("office_match", bundle["score_components"]["office"])
        self.assertIn("web_match_preferred", bundle["score_components"]["web"])

    def test_score_chosen_conflict_detects_margin(self) -> None:
        bundle = {
            "scores": {"web": 80.0, "desktop": 10.0, "chat": 12.0, "office": 0.0, "lab": 0.0}
        }
        self.assertFalse(score_chosen_conflict(chosen_surface="web", score_bundle=bundle, min_margin=8.0))
        self.assertTrue(score_chosen_conflict(chosen_surface="desktop", score_bundle=bundle, min_margin=8.0))

    def test_semantic_scores_boost_supported_surface_when_no_hard_match(self) -> None:
        settings = SimpleNamespace(state_dir="/nonexistent-state-for-test")
        mem = SimpleNamespace()
        with patch(
            "ecosystem.domains.action_router.surface_routing_scores.plan_desktop_route",
            return_value=SimpleNamespace(plan=SimpleNamespace(matched=False)),
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.matches_web_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.matches_office_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.lookup_router_surface_override",
            return_value=None,
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.classify_entry_module",
            return_value=SimpleNamespace(entry_module="general"),
        ), patch(
            "ecosystem.domains.action_router.surface_routing_scores.apply_history_bias_to_entry",
            side_effect=lambda entry, *_args, **_kwargs: entry,
        ):
            bundle = compute_surface_routing_scores(
                "toi can tao report tong hop tren drive va sap lich hop cho tuan sau",
                settings=settings,
                prior_turns=[],
                navigation_memory=mem,
                is_confirmation_only=lambda _m: False,
                desktop_pending_reply=False,
                turn_note={},
                session_id=None,
                mode_override="auto",
            )
        self.assertEqual(bundle["semantic_top_surface"], "office")
        self.assertGreater(bundle["scores"]["office"], bundle["scores"]["chat"])
        self.assertIn("semantic_prototype", bundle["score_components"]["office"])


if __name__ == "__main__":
    unittest.main()
