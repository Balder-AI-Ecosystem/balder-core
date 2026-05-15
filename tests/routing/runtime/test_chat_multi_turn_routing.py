"""Multi-turn routing regression: entry_module / action_surface stay coherent across turns."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ecosystem.domains.action_router import route_turn_surface
from ecosystem.domains.memory.history import ChatHistory
from ecosystem.kernel.intent import IntentDecision
from ecosystem.intelligence.self_model import SelfQueryDecision
from ecosystem.runtime.kernel_router import _build_turn_note, _is_confirmation_only
from ecosystem.runtime.orchestrator import run_turn


def _fake_navigation_memory(*, read=None, save=None, preferred=None, workflow=None, interaction=None):
    return SimpleNamespace(
        parse_save_request=lambda _message: save,
        parse_preferred_site_save_request=lambda _message: preferred,
        parse_workflow_clauses=lambda _message: workflow,
        parse_interaction_request=lambda _message: interaction,
        parse_read_request=lambda _message: read,
    )


def _route(
    message: str,
    prior_turns: list,
    *,
    navigation_memory,
    desktop_pending_reply: bool = False,
    desktop_plan: SimpleNamespace | None = None,
):
    turn_note = _build_turn_note(message, prior_turns)
    if desktop_plan is not None:
        with patch(
            "ecosystem.domains.action_router.surfaces.plan_desktop_route",
            return_value=SimpleNamespace(
                plan=desktop_plan,
                endpoint="desktop.tool.execute",
                confidence=0.9,
                routing_source="desktop_route_contract",
            ),
        ):
            return route_turn_surface(
                message,
                settings=SimpleNamespace(),
                prior_turns=prior_turns,
                navigation_memory=navigation_memory,
                is_confirmation_only=_is_confirmation_only,
                desktop_pending_reply=desktop_pending_reply,
                turn_note=turn_note,
            )
    return route_turn_surface(
        message,
        settings=SimpleNamespace(),
        prior_turns=prior_turns,
        navigation_memory=navigation_memory,
        is_confirmation_only=_is_confirmation_only,
        desktop_pending_reply=desktop_pending_reply,
        turn_note=turn_note,
    )


class MultiTurnSurfaceRoutingTests(unittest.TestCase):
    """Simulate many user turns with shared prior_turns (orchestrator-style)."""

    def test_conversation_switches_general_office_desktop_general(self) -> None:
        nav = _fake_navigation_memory()
        prior: list = []

        d1 = _route("xin chao ban", prior, navigation_memory=nav)
        self.assertFalse(d1.matched)
        self.assertEqual(d1.action_surface, "chat")
        self.assertEqual(d1.entry.entry_module, "general")
        prior.extend(
            [
                {"role": "user", "content": "xin chao ban"},
                {"role": "assistant", "content": "hi", "meta": {"action_surface": "chat"}},
            ]
        )

        d2 = _route("hom nay co bao nhieu email", prior, navigation_memory=nav)
        self.assertTrue(d2.matched)
        self.assertEqual(d2.action_surface, "office")
        self.assertEqual(d2.entry.entry_module, "office")
        prior.extend(
            [
                {"role": "user", "content": "hom nay co bao nhieu email"},
                {"role": "assistant", "content": "stats", "meta": {"action_surface": "office"}},
            ]
        )

        d3 = _route(
            "mo notepad",
            prior,
            navigation_memory=nav,
            desktop_plan=SimpleNamespace(
                matched=True,
                summary="open notepad",
                subject="notepad",
                canonical_target="notepad",
                intent="open_app",
                auto_execute=False,
            ),
        )
        self.assertTrue(d3.matched)
        self.assertEqual(d3.action_surface, "desktop")
        self.assertEqual(d3.entry.entry_module, "desktop")
        prior.extend(
            [
                {"role": "user", "content": "mo notepad"},
                {"role": "assistant", "content": "opened", "meta": {"action_surface": "desktop"}},
            ]
        )

        d4 = _route("cam on ban", prior, navigation_memory=nav)
        self.assertFalse(d4.matched)
        self.assertEqual(d4.action_surface, "chat")
        self.assertEqual(d4.entry.entry_module, "general")

    def test_office_inbox_beats_desktop_open_url_each_turn(self) -> None:
        nav = _fake_navigation_memory()
        fake_desktop = SimpleNamespace(
            matched=True,
            summary="ddg",
            subject="search",
            canonical_target="https://duckduckgo.com/",
            intent="open_url",
            auto_execute=False,
        )
        prior: list = []
        for msg in (
            "mo email giup toi",
            "con hom nay co email moi khong",
            "kiem tra hop thu gmail",
        ):
            d = _route(msg, prior, navigation_memory=nav, desktop_plan=fake_desktop)
            self.assertEqual(d.action_surface, "office", msg=msg)
            self.assertEqual(d.entry.entry_module, "office", msg=msg)
            prior.append({"role": "user", "content": msg})
            prior.append({"role": "assistant", "content": "ok", "meta": {"action_surface": "office"}})

    def test_facebook_form_fill_stays_web_not_office_three_turns(self) -> None:
        nav = _fake_navigation_memory(
            interaction=SimpleNamespace(
                operation="fill",
                label="Email",
                value="a@b.com",
                title="Facebook",
                target="https://www.facebook.com/",
                submit=False,
            )
        )
        prior: list = []
        for msg in (
            "dien Email = demo@example.com tren facebook",
            "roi ban bam nut tiep",
            "tom tat trang facebook",
        ):
            d = _route(msg, prior, navigation_memory=nav)
            self.assertEqual(d.action_surface, "web", msg=msg)
            self.assertNotEqual(d.entry.entry_module, "office", msg=msg)
            prior.append({"role": "user", "content": msg})
            prior.append({"role": "assistant", "content": "step", "meta": {"action_surface": "web"}})

    def test_office_confirmation_short_reply_stays_office(self) -> None:
        nav = _fake_navigation_memory()
        prior = [
            {
                "role": "assistant",
                "content": "Preview send email",
                "meta": {
                    "office_action": {"status": "needs_confirmation", "kind": "send_email"},
                    "control_mode": "chat",
                },
            },
        ]
        d = _route("ok", prior, navigation_memory=nav)
        self.assertTrue(d.matched)
        self.assertEqual(d.action_surface, "office")
        self.assertEqual(d.entry.entry_module, "office")
        self.assertTrue(d.preflight.pending_office_confirmation)

    def test_office_request_beats_desktop_pending_reply_surface(self) -> None:
        """Gmail/inbox phrasing must route to Office even if desktop_pending_reply is True."""
        nav = _fake_navigation_memory()
        fake_desktop = SimpleNamespace(
            matched=True,
            summary="open gmail",
            subject="browser_url",
            canonical_target="https://mail.google.com/",
            intent="open_browser_url",
            auto_execute=False,
        )
        prior: list = []
        d = _route(
            "mo gmail va xem co email moi khong",
            prior,
            navigation_memory=nav,
            desktop_pending_reply=True,
            desktop_plan=fake_desktop,
        )
        self.assertTrue(d.matched)
        self.assertEqual(d.action_surface, "office")
        self.assertEqual(d.entry.entry_module, "office")
        self.assertEqual(d.routing_source, "office_mapping")

    def test_self_system_query_entry_label(self) -> None:
        nav = _fake_navigation_memory()
        d = _route("ban la ai va ban lam duoc gi", [], navigation_memory=nav)
        self.assertEqual(d.entry.entry_module, "self_system")
        self.assertFalse(d.matched)
        self.assertEqual(d.action_surface, "chat")


class MultiTurnRunTurnSmokeTests(unittest.IsolatedAsyncioTestCase):
    """A few full run_turn cycles with isolated history + mocked LLM."""

    def setUp(self) -> None:
        self._tmpdir = Path(tempfile.mkdtemp())
        (self._tmpdir / "state").mkdir(parents=True, exist_ok=True)
        self._hist = ChatHistory(self._tmpdir / "state" / "session_history.json")

        def _gh(_settings=None, _session_id=None):
            return self._hist

        self._p_get_hist = patch("ecosystem.runtime.orchestrator._get_history", _gh)
        self._p_get_hist.start()

    def tearDown(self) -> None:
        self._p_get_hist.stop()
        shutil.rmtree(self._tmpdir, ignore_errors=True)

    async def test_three_general_chat_turns_stable_chat_surface(self) -> None:
        intent_chat = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="",
            answer_model="fast",
            confidence=0.5,
        )
        self_query_off = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )

        with patch(
            "ecosystem.runtime.orchestrator.analyze_intent",
            new=AsyncMock(return_value=intent_chat),
        ):
            with patch(
                "ecosystem.runtime.orchestrator.SelfQueryRouter.route",
                return_value=self_query_off,
            ):
                with patch(
                    "ecosystem.runtime.orchestrator.try_handle_office_turn",
                    new=AsyncMock(return_value=None),
                ):
                    with patch(
                        "ecosystem.runtime.orchestrator.try_handle_navigation_turn",
                        new=AsyncMock(return_value=None),
                    ):
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="Stub assistant reply."),
                        ):
                            r1 = await run_turn("hello routing test")
                            r2 = await run_turn("what is pi approximately")
                            r3 = await run_turn("thanks for the help")

        self.assertEqual(r1.get("action_surface"), "chat")
        self.assertEqual(r1.get("entry_module"), "general")
        self.assertEqual(r2.get("action_surface"), "chat")
        self.assertEqual(r2.get("entry_module"), "general")
        self.assertEqual(r3.get("action_surface"), "chat")
        self.assertEqual(r3.get("entry_module"), "general")

    async def test_office_miss_fail_closed_without_web_fallback(self) -> None:
        fake_route = SimpleNamespace(
            turn_kind="action",
            action_surface="office",
            domain_bucket="work",
            handler_family="office_email",
            routing_source="office_router",
            matched=True,
            desktop_plan=SimpleNamespace(
                matched=True,
                summary="open gmail",
                subject="gmail",
                canonical_target="https://mail.google.com/",
                intent="open_url",
                auto_execute=False,
            ),
            entry=SimpleNamespace(entry_module="office", confidence=0.92, reason="office_lexical", fallback=False),
            preflight=SimpleNamespace(
                pending_desktop_confirm_reply=False,
                pending_office_confirmation=False,
                active_workspace_hint=None,
            ),
            to_metadata=lambda: {
                "turn_kind": "action",
                "action_surface": "office",
                "domain_bucket": "work",
                "handler_family": "office_email",
                "routing_source": "office_router",
                "mode_override": "auto",
                "entry_module": "office",
                "entry_confidence": 0.92,
                "entry_reason": "office_lexical",
                "entry_fallback": False,
                "preflight_pending_desktop": False,
                "preflight_pending_office": False,
                "preflight_active_workspace_hint": None,
            },
        )
        self_query_off = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        intent_chat = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="",
            answer_model="fast",
            confidence=0.5,
        )
        with patch("ecosystem.runtime.orchestrator.route_turn_surface", return_value=fake_route):
            with patch(
                "ecosystem.runtime.orchestrator.compute_surface_routing_scores",
                return_value={
                    "scores": {"office": 100.0, "web": 94.0, "desktop": 72.0, "chat": 12.0, "lab": 0.0},
                    "top_surface": "office",
                    "top_score": 100.0,
                    "runner_up_surface": "web",
                    "runner_up_score": 94.0,
                },
            ):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=intent_chat)):
                    with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query_off):
                        with patch("ecosystem.runtime.orchestrator.try_handle_office_turn", new=AsyncMock(return_value=None)) as office_mock:
                            with patch("ecosystem.runtime.orchestrator.try_handle_navigation_turn", new=AsyncMock(return_value={"content": "web-should-not-run"})) as web_mock:
                                with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="chat-should-not-run")):
                                    result = await run_turn("mo gmail roi click nut tiep tren trang web")

        self.assertEqual(result["action"], "route_dispatch_failed")
        self.assertEqual(result["intent"], "route_dispatch_failed")
        self.assertIn("route_dispatch_failed", str(result.get("route_error", {}).get("reason")))
        self.assertEqual(result["action_surface"], "office")
        office_mock.assert_awaited_once()
        web_mock.assert_not_awaited()

    async def test_web_miss_fail_closed_without_office_fallback(self) -> None:
        fake_route = SimpleNamespace(
            turn_kind="action",
            action_surface="web",
            domain_bucket="research",
            handler_family="web_search",
            routing_source="web_router",
            mode_override="auto",
            matched=True,
            desktop_plan=SimpleNamespace(matched=False, summary="", subject="", canonical_target="", intent="", auto_execute=False),
            entry=SimpleNamespace(entry_module="research", confidence=0.9, reason="web_lexical", fallback=False),
            preflight=SimpleNamespace(
                pending_desktop_confirm_reply=False,
                pending_office_confirmation=False,
                active_workspace_hint=None,
            ),
            route_envelope={
                "action_surface": "web",
                "endpoint": "web.search.news",
                "requires_execution": True,
                "confidence": 0.84,
            },
            to_metadata=lambda: {
                "turn_kind": "action",
                "action_surface": "web",
                "domain_bucket": "research",
                "handler_family": "web_search",
                "routing_source": "web_router",
                "mode_override": "auto",
                "entry_module": "research",
                "entry_confidence": 0.9,
                "entry_reason": "web_lexical",
                "entry_fallback": False,
                "preflight_pending_desktop": False,
                "preflight_pending_office": False,
                "preflight_active_workspace_hint": None,
            },
        )
        self_query_off = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        intent_chat = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="",
            answer_model="fast",
            confidence=0.5,
        )

        with patch("ecosystem.runtime.orchestrator.route_turn_surface", return_value=fake_route):
            with patch(
                "ecosystem.runtime.orchestrator.compute_surface_routing_scores",
                return_value={
                    "scores": {"web": 100.0, "office": 92.0, "desktop": 22.0, "chat": 10.0, "lab": 0.0},
                    "top_surface": "web",
                    "top_score": 100.0,
                    "runner_up_surface": "office",
                    "runner_up_score": 92.0,
                },
            ):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=intent_chat)):
                    with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query_off):
                        with patch("ecosystem.runtime.orchestrator.try_handle_navigation_turn", new=AsyncMock(return_value=None)) as web_mock:
                            with patch("ecosystem.runtime.orchestrator.try_handle_office_turn", new=AsyncMock(return_value={"content": "office-should-not-run"})) as office_mock:
                                with patch("ecosystem.runtime.orchestrator.LLMClient.generate", new=AsyncMock(return_value="chat-should-not-run")):
                                    result = await run_turn("tim tin AI hom nay")

        self.assertEqual(result["action"], "route_dispatch_failed")
        self.assertEqual(result["intent"], "route_dispatch_failed")
        self.assertIn("route_dispatch_failed", str(result.get("route_error", {}).get("reason")))
        self.assertEqual(result["action_surface"], "web")
        web_mock.assert_awaited_once()
        office_mock.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
