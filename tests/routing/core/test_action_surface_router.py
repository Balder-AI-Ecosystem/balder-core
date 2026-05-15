import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.domains.action_router import route_turn_surface


def _fake_navigation_memory(*, read=None, save=None, preferred=None, workflow=None, interaction=None):
    return SimpleNamespace(
        parse_save_request=lambda _message: save,
        parse_preferred_site_save_request=lambda _message: preferred,
        parse_workflow_clauses=lambda _message: workflow,
        parse_interaction_request=lambda _message: interaction,
        parse_read_request=lambda _message: read,
    )


def _desktop_route(plan):
    return SimpleNamespace(plan=plan, endpoint="desktop.tool.execute", confidence=0.9, routing_source="desktop_route_contract")


class ActionSurfaceRouterTests(unittest.TestCase):
    def test_routes_desktop_work_turn(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=True,
                summary="open cursor",
                subject="cursor",
                canonical_target="cursor",
                intent="focus_window",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "mo cursor va focus file nay",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.turn_kind, "action")
        self.assertEqual(decision.action_surface, "desktop")
        self.assertEqual(decision.domain_bucket, "work")

    def test_manual_chat_mode_blocks_action_routing(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=True,
                summary="open browser",
                subject="browser",
                canonical_target="browser",
                intent="open_url",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "mo trinh duyet giup toi",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
                mode_override="chat",
            )

        self.assertFalse(decision.matched)
        self.assertEqual(decision.turn_kind, "chat")
        self.assertEqual(decision.action_surface, "chat")
        self.assertFalse(decision.desktop_plan.matched)
        self.assertEqual(decision.to_metadata()["mode_override"], "chat")
        self.assertEqual(decision.routing_source, "manual_chat_mode")

    def test_manual_actions_mode_allows_action_routing(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=True,
                summary="open browser",
                subject="browser",
                canonical_target="browser",
                intent="open_url",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "mo trinh duyet giup toi",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
                mode_override="actions",
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.turn_kind, "action")
        self.assertEqual(decision.action_surface, "desktop")
        self.assertEqual(decision.to_metadata()["mode_override"], "actions")

    def test_autonomy_cycle_report_word_does_not_route_to_office(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(matched=False)),
        ):
            decision = route_turn_surface(
                "execute: Hay trigger mot Autonomy Cycle ngay bay gio va bao cao chi tiet tung phase cho toi.",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
                mode_override="actions",
            )

        self.assertEqual(decision.action_surface, "chat")
        self.assertEqual(decision.route_envelope["endpoint"], "chat.response")
        self.assertEqual(decision.routing_source, "autonomy_control_gate")

    def test_routes_web_entertainment_turn(self) -> None:
        navigation_memory = _fake_navigation_memory(read={"kind": "read"})
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "co phim gi moi hom nay ko",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "web")
        self.assertEqual(decision.domain_bucket, "entertainment")
        self.assertEqual(decision.handler_family, "web_entertainment")

    def test_office_surface_before_desktop_when_both_match(self) -> None:
        """Email/inbox requests must not lose to generic desktop open_url (plan: module-first)."""
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=True,
                summary="open search",
                subject="ddg",
                canonical_target="https://duckduckgo.com/",
                intent="open_url",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "ban hay mo email cua toi len va xem hom nay co email nao moi duoc gui den ko",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "office")
        self.assertEqual(decision.handler_family, "office_email")
        self.assertEqual(decision.balder_route_plan["intent_class"], "PERFORM_ACTION")
        self.assertEqual(decision.balder_route_plan["capability_group"], "office.email")
        self.assertEqual(decision.entry.entry_module, "office")
        self.assertGreaterEqual(decision.entry.confidence, 0.9)

    def test_routes_office_turn(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "gui email den client@example.com tieu de demo",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "office")
        self.assertEqual(decision.handler_family, "office_email")

    def test_routes_accented_multi_action_email_turn_to_workflow(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "m\u1edf email c\u1ee7a t\u00f4i xem c\u00f3 email m\u1edbi n\u00e0o ko",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "workflow")
        self.assertEqual(decision.routing_source, "workflow_steps_detected")
        self.assertEqual(
            decision.workflow_steps,
            ["m\u1edf email c\u1ee7a t\u00f4i", "xem c\u00f3 email m\u1edbi n\u00e0o ko"],
        )

    def test_routes_drive_report_prompt_to_office(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "phan tich bao cao q2 giup toi",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "office")
        self.assertEqual(decision.handler_family, "office_drive")

    def test_routes_multi_agent_lab_prompt_to_lab_surface(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "lab: Multi-Agent Lab Loop demo - tim va fix logic gap trong knowledge retrieval",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertEqual(decision.action_surface, "lab")
        self.assertEqual(decision.handler_family, "multi_agent_lab")
        self.assertEqual(decision.routing_source, "lab_entry")

    def test_routes_self_upgrade_showcase_prompt_to_lab_surface(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "Showcase 3.2 Self-Upgrade Pipeline: show scenario detected readable_model_error_message",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertEqual(decision.action_surface, "lab")
        self.assertEqual(decision.entry.entry_module, "lab")

    def test_route_envelope_forces_lab_sandbox_before_reasoning_fallback(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=True,
                summary="run command",
                subject="terminal",
                canonical_target="terminal",
                intent="terminal_command",
                auto_execute=False,
            )),
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_web_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_office_turn",
            return_value=False,
        ):
            decision = route_turn_surface(
                "Run a lab sandbox smoke command that prints hello and verify artifact.",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "lab")
        self.assertEqual(decision.route_envelope["endpoint"], "lab.sandbox.run")
        self.assertEqual(decision.routing_source, "route_envelope")

    def test_route_envelope_pivots_forbidden_email_send_to_calendar_handler(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "Check my calendar today, do not send email.",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "office")
        self.assertEqual(decision.handler_family, "office_calendar")
        self.assertEqual(decision.route_envelope["endpoint"], "office.calendar_agenda")

    def test_returns_chat_when_no_action_matches(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "ban nghi sao ve kien truc nay",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertFalse(decision.matched)
        self.assertEqual(decision.turn_kind, "chat")
        self.assertEqual(decision.action_surface, "chat")

    def test_generic_memory_workflow_does_not_route_to_web(self) -> None:
        navigation_memory = _fake_navigation_memory(
            workflow=(
                "ghi nho nguoi dung dang kiem tra flow dashboard",
                "tra loi ngan la da ghi nho",
            )
        )
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "ghi nho nguoi dung dang kiem tra flow dashboard, sau do tra loi ngan la da ghi nho",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertFalse(decision.matched)
        self.assertEqual(decision.action_surface, "chat")

    def test_semantic_router_routes_ambiguous_office_turn_without_hard_match(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_office_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_web_turn",
            return_value=False,
        ):
            decision = route_turn_surface(
                "toi can tao report tong hop tren drive va sap lich hop cho tuan sau",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "office")
        self.assertEqual(decision.routing_source, "office_mapping")

    def test_semantic_router_routes_ambiguous_web_turn_without_hard_match(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_office_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_web_turn",
            return_value=False,
        ):
            decision = route_turn_surface(
                "vao facebook tim group abc va doc bai viet moi nhat cho toi",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "web")
        self.assertEqual(decision.routing_source, "web_mapping")

    def test_semantic_router_does_not_invent_desktop_route(self) -> None:
        navigation_memory = _fake_navigation_memory()
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_office_turn",
            return_value=False,
        ), patch(
            "ecosystem.domains.action_router.surfaces.matches_web_turn",
            return_value=False,
        ):
            decision = route_turn_surface(
                "mo mot ung dung tren may cua toi",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertFalse(decision.matched)
        self.assertEqual(decision.action_surface, "chat")
        self.assertNotEqual(decision.entry.entry_module, "research")

    def test_browser_workflow_still_routes_to_web(self) -> None:
        navigation_memory = _fake_navigation_memory(
            workflow=(
                "mo https://example.com",
                "click start",
            )
        )
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=_desktop_route(SimpleNamespace(
                matched=False,
                summary="",
                subject="",
                canonical_target="",
                intent="general_chat",
                auto_execute=False,
            )),
        ):
            decision = route_turn_surface(
                "mo https://example.com roi click start",
                settings=SimpleNamespace(),
                prior_turns=[],
                navigation_memory=navigation_memory,
                is_confirmation_only=lambda _message: False,
            )

        self.assertTrue(decision.matched)
        self.assertEqual(decision.action_surface, "web")


if __name__ == "__main__":
    unittest.main()
