import json
import shutil
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.domains.action_router import route_turn_surface
from ecosystem.domains.action_router.routing_self_repair import (
    detect_router_correction,
    lookup_router_surface_override,
    record_router_correction,
)


def _fake_navigation_memory():
    return SimpleNamespace(
        parse_save_request=lambda _message: None,
        parse_preferred_site_save_request=lambda _message: None,
        parse_workflow_clauses=lambda _message: None,
        parse_interaction_request=lambda _message: None,
        parse_read_request=lambda _message: None,
    )


def _desktop_route(plan):
    return SimpleNamespace(
        plan=plan,
        endpoint="desktop.tool.execute",
        confidence=0.9,
        routing_source="desktop_route_contract",
    )


class RouterSelfRepairTests(unittest.TestCase):
    def test_user_correction_creates_exact_surface_override(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"router_self_repair_{uuid.uuid4().hex}"
        try:
            prior_turns = [
                {"role": "user", "content": "hay tim tren mang tin moi ve agent stagnation"},
                {
                    "role": "assistant",
                    "content": "Tra loi chat binh thuong.",
                    "meta": {
                        "action_surface": "chat",
                        "intent": "general_chat",
                        "action": "answer",
                        "routing_source": "default_chat",
                    },
                },
            ]

            correction = detect_router_correction(
                "Sai rồi, câu này phải dùng browser/web",
                prior_turns,
                session_id="test",
            )
            self.assertIsNotNone(correction)
            payload = record_router_correction(state_dir, correction)

            override = lookup_router_surface_override(state_dir, "hay tim tren mang tin moi ve agent stagnation")

            self.assertEqual(payload["expected_action_surface"], "web")
            self.assertIsNotNone(override)
            self.assertEqual(override["expected_action_surface"], "web")
            self.assertTrue((state_dir / "router_self_repair" / "incidents.jsonl").exists())
            self.assertTrue((state_dir / "router_self_repair" / "regressions.jsonl").exists())
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)

    def test_surface_router_uses_learned_override(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"router_self_repair_{uuid.uuid4().hex}"
        try:
            override_dir = state_dir / "router_self_repair"
            override_dir.mkdir(parents=True, exist_ok=True)
            (override_dir / "overrides.json").write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "normalized_message": "ban nghi sao ve kien truc nay",
                                "original_message": "ban nghi sao ve kien truc nay",
                                "expected_action_surface": "office",
                                "enabled": True,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            fake_settings = SimpleNamespace(state_dir=state_dir)
            with patch(
                "ecosystem.domains.action_router.surfaces.plan_desktop_route",
                return_value=_desktop_route(
                    SimpleNamespace(
                        matched=False,
                        summary="",
                        subject="",
                        canonical_target="",
                        intent="",
                        auto_execute=False,
                    )
                ),
            ):
                decision = route_turn_surface(
                    "ban nghi sao ve kien truc nay",
                    settings=fake_settings,
                    prior_turns=[],
                    navigation_memory=_fake_navigation_memory(),
                    is_confirmation_only=lambda _message: False,
                )

            self.assertEqual(decision.action_surface, "office")
            self.assertEqual(decision.routing_source, "router_self_repair_override")
        finally:
            shutil.rmtree(state_dir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
