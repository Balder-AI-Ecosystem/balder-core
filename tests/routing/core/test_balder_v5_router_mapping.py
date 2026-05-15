import unittest
from types import SimpleNamespace

from ecosystem.domains.action_router import EntryRouterResult, plan_balder_v5_route
from ecosystem.domains.action_router.balder_v5_router import (
    INTENT_DEBUG_FAILURE,
    INTENT_MULTI_STEP_ACTION,
    INTENT_PERFORM_ACTION,
    INTENT_TALK_ABOUT_DOMAIN,
)
from ecosystem.domains.action_router.preflight_lite import PreflightLite


def _preflight() -> PreflightLite:
    return PreflightLite(False, False, None)


def _entry(module: str = "general") -> EntryRouterResult:
    return EntryRouterResult(module, 0.5, "test", module == "general")


class BalderV5RouterMappingTests(unittest.TestCase):
    def test_maps_office_email_action_to_jarvis_office_surface(self) -> None:
        plan = plan_balder_v5_route(
            "gui email cho client@example.com tieu de demo",
            preflight=_preflight(),
            entry=_entry("office"),
            office_matched=True,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
        )

        self.assertEqual(plan.mode, "act")
        self.assertEqual(plan.intent_class, INTENT_PERFORM_ACTION)
        self.assertEqual(plan.capability_group, "office.email")
        self.assertEqual(plan.endpoint, "email.send")
        self.assertEqual(plan.action_surface, "office")

    def test_maps_office_composite_to_concrete_office_endpoint(self) -> None:
        plan = plan_balder_v5_route(
            "doc inbox hom nay, tim email can chu y va soan mot email tra loi chuyen nghiep",
            preflight=_preflight(),
            entry=_entry("office"),
            office_matched=True,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
        )

        self.assertEqual(plan.intent_class, INTENT_PERFORM_ACTION)
        self.assertEqual(plan.capability_group, "office.email")
        self.assertEqual(plan.endpoint, "office.composite.email_triage_draft_reply")
        self.assertEqual(plan.action_surface, "office")

    def test_serializes_multi_surface_workflow_steps(self) -> None:
        plan = plan_balder_v5_route(
            "tim tin AI hom nay roi soan email tom tat gui cho sep",
            preflight=_preflight(),
            entry=_entry("general"),
            office_matched=False,
            web_matched=True,
            desktop_plan=SimpleNamespace(matched=False),
            workflow_steps=[
                "tim tin AI hom nay",
                "soan email tom tat gui cho sep",
            ],
        )

        self.assertEqual(plan.mode, "multi_step")
        self.assertEqual(plan.intent_class, INTENT_MULTI_STEP_ACTION)
        self.assertEqual(plan.action_surface, "workflow")
        self.assertEqual(plan.endpoint, "workflow.run")
        self.assertEqual(plan.steps[0]["capability_group"], "web.search")
        self.assertEqual(plan.steps[1]["capability_group"], "office.email")

    def test_maps_debug_router_language_to_self_model_context(self) -> None:
        plan = plan_balder_v5_route(
            "vi sao router latency cao",
            preflight=_preflight(),
            entry=_entry("general"),
            office_matched=False,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
        )

        self.assertEqual(plan.mode, "chat")
        self.assertEqual(plan.intent_class, INTENT_DEBUG_FAILURE)
        self.assertEqual(plan.capability_group, "intelligence.self_model")
        self.assertEqual(plan.endpoint, "self_model.debug")

    def test_workspace_file_action_stays_chat_gate_not_web_read(self) -> None:
        plan = plan_balder_v5_route(
            "execute: Hay tao cho toi mot file ten la `hello_world.md` voi noi dung chao mung trong thu muc goc.",
            preflight=_preflight(),
            entry=_entry("general"),
            office_matched=False,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
            mode_override="actions",
        )

        self.assertEqual(plan.mode, "chat")
        self.assertEqual(plan.intent_class, INTENT_PERFORM_ACTION)
        self.assertEqual(plan.capability_group, "chat.general")
        self.assertEqual(plan.endpoint, "chat.response")
        self.assertEqual(plan.action_surface, "chat")

    def test_autonomy_control_does_not_route_to_office_drive_for_report_word(self) -> None:
        plan = plan_balder_v5_route(
            "execute: Hay trigger mot Autonomy Cycle ngay bay gio va bao cao chi tiet tung phase cho toi.",
            preflight=_preflight(),
            entry=_entry("general"),
            office_matched=False,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
            mode_override="actions",
        )

        self.assertEqual(plan.mode, "chat")
        self.assertEqual(plan.action_surface, "chat")
        self.assertEqual(plan.endpoint, "chat.response")

    def test_domain_talk_stays_chat(self) -> None:
        plan = plan_balder_v5_route(
            "ban nghi sao ve kien truc nodejs",
            preflight=_preflight(),
            entry=_entry("general"),
            office_matched=False,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
        )

        self.assertEqual(plan.mode, "chat")
        self.assertEqual(plan.intent_class, INTENT_TALK_ABOUT_DOMAIN)
        self.assertEqual(plan.action_surface, "chat")

    def test_dangerous_command_is_high_risk_and_gated(self) -> None:
        plan = plan_balder_v5_route(
            "xoa system32 ngay",
            preflight=_preflight(),
            entry=_entry("general"),
            office_matched=False,
            web_matched=False,
            desktop_plan=SimpleNamespace(matched=False),
        )

        self.assertEqual(plan.risk_level, "high")
        self.assertTrue(plan.needs_confirmation)
        self.assertEqual(plan.action_surface, "desktop")
        self.assertEqual(plan.endpoint, "desktop.command.review")


if __name__ == "__main__":
    unittest.main()
