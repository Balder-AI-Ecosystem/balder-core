import unittest
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.kernel.intent import IntentDecision
from ecosystem.runtime.orchestrator import run_turn


class OrchestratorDesktopStageTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_executes_policy_approved_youtube_open_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo youtube"]
        fake_history.save = Mock()
        decision = IntentDecision(
            mode="execute",
            intent="open_website",
            complexity="low",
            needs_knowledge=False,
            needs_execution=True,
            refined_query="mo youtube",
            answer_model="reasoning",
            confidence=0.9,
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "completed",
                        "detail": "Browser open request issued.",
                        "output": {"evidence": {"url": "https://www.youtube.com"}},
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("mo youtube")

        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "desktop_action")
        self.assertIsNone(result["pending_action"])
        self.assertEqual(result["desktop_action"]["tool_status"], "completed")
        self.assertIn("youtube.com", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_focus_window_executes_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", 'USER: focus "Facebook"']
        fake_history.save = Mock()
        decision = IntentDecision(
            mode="execute",
            intent="focus_window",
            complexity="low",
            needs_knowledge=False,
            needs_execution=True,
            refined_query='focus "Facebook"',
            answer_model="reasoning",
            confidence=0.9,
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "completed",
                        "detail": "GUI window activated.",
                        "output": {"evidence": {"window_title": "Facebook", "activated": True}},
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn('focus "Facebook"')

        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["action"], "desktop_action")
        self.assertEqual(result["desktop_action"]["tool_status"], "completed")
        self.assertIn("Facebook", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_desktop_action_stores_pending_confirmation(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", 'USER: type "hello world" into "Facebook"']
        fake_history.save = Mock()
        decision = IntentDecision(
            mode="execute",
            intent="desktop_type",
            complexity="low",
            needs_knowledge=False,
            needs_execution=True,
            refined_query='type "hello world" into "Facebook"',
            answer_model="reasoning",
            confidence=0.9,
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "awaiting_confirmation",
                        "detail": "Confirmation required.",
                        "confirmation_token": "confirm-desktop-1",
                        "preview": {
                            "window_title": "Facebook",
                            "expected_process_id": 456,
                            "expected_window_handle": "ABCD",
                        },
                        "output": {"evidence": {}},
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn('type "hello world" into "Facebook"')

        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["desktop_action"]["tool_status"], "awaiting_confirmation")
        self.assertEqual(result["pending_action"]["control_mode"], "desktop")
        self.assertEqual(result["pending_action"]["confirmation_token"], "confirm-desktop-1")
        self.assertEqual(result["pending_action"]["parameters"]["expected_process_id"], 456)
        self.assertEqual(result["pending_action"]["parameters"]["expected_window_handle"], "ABCD")
        self.assertIn("Tra loi `ok`", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_confirms_pending_desktop_action(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ok"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch(
                "ecosystem.runtime.orchestrator._latest_desktop_pending_action",
                return_value={
                    "control_mode": "desktop",
                    "action": "desktop_tool_confirmation",
                    "summary": "Type text into Facebook",
                    "intent": "type_window_text",
                    "subject": "window_type",
                    "adapter_name": "gui",
                    "tool_action": "send_keys",
                    "target": "Facebook",
                    "parameters": {
                        "window_title": "Facebook",
                        "keys": "hello world",
                        "expected_process_id": 456,
                        "expected_window_handle": "ABCD",
                    },
                    "canonical_target": "Facebook",
                    "confirmation_token": "confirm-desktop-1",
                },
            ):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock()) as analyze:
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "completed",
                            "detail": "GUI key sequence sent.",
                            "output": {"evidence": {"window_title": "Facebook", "keys": "hello world"}},
                        },
                    ) as execute:
                        result = await run_turn("ok")

        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["action"], "desktop_action_confirmed")
        self.assertIn("Facebook", result["content"])
        self.assertEqual(result["desktop_action"]["status"], "completed")
        self.assertEqual(analyze.await_count, 0)
        execute.assert_called_once()
        request = execute.call_args.args[0]
        self.assertEqual(request.confirmation_token, "confirm-desktop-1")
        self.assertTrue(request.confirmed)
        self.assertEqual(request.parameters["expected_process_id"], 456)
        self.assertEqual(request.parameters["expected_window_handle"], "ABCD")

    async def test_run_turn_confirmation_reports_window_identity_mismatch(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ok"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch(
                "ecosystem.runtime.orchestrator._latest_desktop_pending_action",
                return_value={
                    "control_mode": "desktop",
                    "action": "desktop_tool_confirmation",
                    "summary": "Type text into Facebook",
                    "intent": "type_window_text",
                    "subject": "window_type",
                    "adapter_name": "gui",
                    "tool_action": "send_keys",
                    "target": "Facebook",
                    "parameters": {
                        "window_title": "Facebook",
                        "keys": "hello world",
                        "expected_process_id": 456,
                        "expected_window_handle": "ABCD",
                    },
                    "canonical_target": "Facebook",
                    "confirmation_token": "confirm-desktop-1",
                },
            ):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock()) as analyze:
                    with patch(
                        "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                        return_value={
                            "status": "blocked",
                            "detail": "Desktop confirmation expired because the target window identity changed before execution.",
                            "output": {
                                "evidence": {
                                    "identity_mismatch": True,
                                    "preview_process_id": 456,
                                    "execution_process_id": 999,
                                }
                            },
                            "failure_category": "verification_failed",
                        },
                    ) as execute:
                        result = await run_turn("ok")

        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["action"], "desktop_action_confirmed")
        self.assertEqual(result["desktop_action"]["status"], "blocked")
        self.assertIn("identity changed", result["content"].lower())
        self.assertEqual(analyze.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_cancels_pending_desktop_action(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: huy"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch(
                "ecosystem.runtime.orchestrator._latest_desktop_pending_action",
                return_value={
                    "control_mode": "desktop",
                    "action": "desktop_tool_confirmation",
                    "summary": "Type text into Facebook",
                    "confirmation_token": "confirm-desktop-1",
                },
            ):
                with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock()) as analyze:
                    result = await run_turn("huy")

        self.assertEqual(result["model"], "desktop_action")
        self.assertEqual(result["action"], "desktop_action_cancelled")
        self.assertIn("huy", result["content"].lower())
        self.assertEqual(analyze.await_count, 0)


if __name__ == "__main__":
    unittest.main()