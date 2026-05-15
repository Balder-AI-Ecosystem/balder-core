import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.domains.action_router import (
    apply_history_bias_to_entry,
    record_routing_outcome,
    route_turn_surface,
    routing_profile_stats,
)
from ecosystem.domains.action_router.entry_router import EntryRouterResult
from ecosystem.domains.action_router.preflight_lite import PreflightLite


def _fake_navigation_memory():
    return SimpleNamespace(
        parse_save_request=lambda _message: None,
        parse_preferred_site_save_request=lambda _message: None,
        parse_workflow_clauses=lambda _message: None,
        parse_interaction_request=lambda _message: None,
        parse_read_request=lambda _message: None,
    )


class RoutingAdaptationTests(unittest.TestCase):
    def _profile_patch(self):
        stack = ExitStack()
        stack.enter_context(
            patch(
                "ecosystem.domains.action_router.routing_adaptation._profile_path",
                return_value=Path(self._tmp.name) / "chat_routing_profile.json",
            )
        )
        stack.enter_context(
            patch(
                "ecosystem.domains.action_router.routing_adaptation._load_profile",
                side_effect=self._load_profile,
            )
        )
        stack.enter_context(
            patch(
                "ecosystem.domains.action_router.routing_adaptation._save_profile",
                side_effect=self._save_profile,
            )
        )
        return stack

    def _load_profile(self):
        return {
            "version": self._profile_state.get("version", 1),
            "updated_at": self._profile_state.get("updated_at", ""),
            "buckets": dict(self._profile_state.get("buckets", {})),
        }

    def _save_profile(self, data):
        self._profile_state = {
            "version": int(data.get("version") or 1),
            "updated_at": data.get("updated_at", ""),
            "buckets": dict(data.get("buckets") or {}),
        }

    def test_reinforces_matching_entry_after_history(self) -> None:
        msg = "routing adaptation reinforce office phrase"
        preflight = PreflightLite(False, False, None)
        base = EntryRouterResult("office", 0.5, "office_lexical", False)
        with self._profile_patch():
            for _ in range(3):
                record_routing_outcome(
                    message=msg,
                    entry_module="office",
                    action_surface="office",
                    session_id="default",
                )
            biased = apply_history_bias_to_entry(base, msg, preflight, session_id="default")
        self.assertGreater(biased.confidence, base.confidence)
        self.assertIn("learned_reinforce", biased.reason)

    def test_overrides_fallback_general_when_history_strong(self) -> None:
        msg = "xyzzy plugh desktop learn routing bias phrase"
        preflight = PreflightLite(False, False, None)
        base = EntryRouterResult("general", 0.35, "default_general", True)
        with self._profile_patch():
            for _ in range(4):
                record_routing_outcome(
                    message=msg,
                    entry_module="desktop",
                    action_surface="desktop",
                    session_id="default",
                )
            record_routing_outcome(
                message=msg,
                entry_module="general",
                action_surface="chat",
                session_id="default",
            )
            biased = apply_history_bias_to_entry(base, msg, preflight, session_id="default")
        self.assertEqual(biased.entry_module, "desktop")
        self.assertFalse(biased.fallback)
        self.assertEqual(biased.reason, "learned_history_override")

    def test_skips_when_pending_desktop_confirm(self) -> None:
        msg = "routing adaptation pending skip phrase"
        preflight = PreflightLite(True, False, None)
        base = EntryRouterResult("general", 0.35, "default_general", True)
        with self._profile_patch():
            for _ in range(5):
                record_routing_outcome(
                    message=msg,
                    entry_module="desktop",
                    action_surface="desktop",
                    session_id="default",
                )
            biased = apply_history_bias_to_entry(base, msg, preflight, session_id="default")
        self.assertEqual(biased.entry_module, base.entry_module)

    def test_session_scoped_bucket(self) -> None:
        msg = "session scoped routing adaptation phrase"
        preflight = PreflightLite(False, False, None)
        base = EntryRouterResult("general", 0.35, "default_general", True)
        with self._profile_patch():
            for _ in range(4):
                record_routing_outcome(
                    message=msg,
                    entry_module="lab",
                    action_surface="chat",
                    session_id="sess-a",
                )
            biased_same = apply_history_bias_to_entry(base, msg, preflight, session_id="sess-a")
            biased_other = apply_history_bias_to_entry(base, msg, preflight, session_id="sess-b")
        self.assertEqual(biased_same.entry_module, "lab")
        self.assertEqual(biased_other.entry_module, "general")

    def test_route_turn_surface_uses_learned_override(self) -> None:
        msg = "xyzzy plugh route surface learn desktop phrase"
        navigation_memory = _fake_navigation_memory()
        settings = SimpleNamespace()
        with self._profile_patch():
            for _ in range(4):
                record_routing_outcome(
                    message=msg,
                    entry_module="desktop",
                    action_surface="desktop",
                    session_id="default",
                )
            with patch(
                "ecosystem.domains.action_router.surfaces.plan_desktop_route",
                return_value=SimpleNamespace(
                    plan=SimpleNamespace(
                        matched=False,
                        summary="",
                        subject="",
                        canonical_target="",
                        intent="general_chat",
                        auto_execute=False,
                    ),
                    endpoint="desktop.no_match",
                    confidence=0.0,
                    routing_source="desktop_route_contract",
                ),
            ):
                decision = route_turn_surface(
                    msg,
                    settings=settings,
                    prior_turns=[],
                    navigation_memory=navigation_memory,
                    is_confirmation_only=lambda _message: False,
                    session_id="default",
                )
        self.assertEqual(decision.entry.entry_module, "desktop")
        self.assertEqual(decision.entry.reason, "learned_history_override")

    def test_routing_profile_stats_reports_path(self) -> None:
        with self._profile_patch():
            record_routing_outcome(
                message="stats probe routing adaptation",
                entry_module="general",
                action_surface="chat",
                session_id="default",
            )
            stats = routing_profile_stats()
        self.assertIn("chat_routing_profile.json", stats["path"])
        self.assertGreaterEqual(stats["bucket_count"], 1)

    def setUp(self) -> None:
        self._tmp = Path("runtime/tmp/test-routing-adaptation")
        self._tmp.mkdir(parents=True, exist_ok=True)
        self._profile_state = {"version": 1, "updated_at": "", "buckets": {}}

    def tearDown(self) -> None:
        self._profile_state = {"version": 1, "updated_at": "", "buckets": {}}


if __name__ == "__main__":
    unittest.main()
