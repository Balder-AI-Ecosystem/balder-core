import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.cognition.intent import IntentDecision
from ecosystem.llm.models import get_model_roles
from ecosystem.memory.navigation import NavigationDestination, NavigationSaveRequest, NavigationSaveResult
from ecosystem.self_model.router import SelfQueryDecision
from ecosystem.runtime.orchestrator import (
    _build_desktop_action_tool_request,
    _control_for_desktop_action,
    _format_desktop_action_response,
    _build_system_prompt,
    _merge_context,
    _pick_chat_response_model,
    _should_escalate_reasoning,
    run_turn,
)
from ecosystem.execution import route_desktop_action


class OrchestratorPromptTests(unittest.TestCase):
    def test_system_prompt_contains_local_first_rules(self) -> None:
        prompt = _build_system_prompt("plan", "sample context")

        self.assertIn("runtime/data/knowledge as the primary working knowledge root", prompt)
        self.assertIn("runtime/data/external_brain as supplementary knowledge and long-term memory", prompt)
        self.assertIn("runtime/data/external_brain/graph_system as the relationship and topology map", prompt)
        self.assertIn("prefer local knowledge for runtime and project-specific decisions", prompt)
        self.assertIn("[KNOWLEDGE_CONTEXT]", prompt)
        self.assertIn("prefer SELF_MODEL_CONTEXT before GRAPH_CONTEXT or docs", prompt)

    def test_merge_context_skips_empty_segments(self) -> None:
        merged = _merge_context("recent", "", "lab", "   ", "graph")

        self.assertEqual(merged, "recent\n\nlab\n\ngraph")

    def test_reasoning_escalation_scores_architecture_priority(self) -> None:
        decision = IntentDecision(
            mode="plan",
            intent="architecture_planning",
            complexity="high",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="uu tien nang cap kien truc",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )

        contract = _should_escalate_reasoning(
            message="dua tren kien truc hien tai nen uu tien nang cap gi truoc",
            intent=decision,
            control_mode="chat",
            prior_turns=[],
            self_query=self_query,
        )

        self.assertTrue(contract["should_escalate"])
        self.assertEqual(contract["reason"], "strategic_reasoning")
        self.assertEqual(contract["target_role"], "planner_reasoner")
        self.assertTrue(contract["advisory_only"])

    def test_reasoning_escalation_skips_simple_chat(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="hello",
            answer_model="fast",
            confidence=0.9,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )

        contract = _should_escalate_reasoning(
            message="hello",
            intent=decision,
            control_mode="chat",
            prior_turns=[],
            self_query=self_query,
        )

        self.assertFalse(contract["should_escalate"])
        self.assertEqual(contract["reason"], "not_needed")

    def test_reasoning_escalation_routes_ambiguous_reply_to_judge_role(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="tiep di",
            answer_model="reasoning",
            confidence=0.7,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )

        contract = _should_escalate_reasoning(
            message="tiep di",
            intent=decision,
            control_mode="chat",
            prior_turns=[
                {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
                {"role": "assistant", "content": "Toi da tom tat phan dau. Ban muon tiep tuc khong?"},
            ],
            self_query=self_query,
        )

        self.assertTrue(contract["should_escalate"])
        self.assertEqual(contract["reason"], "ambiguous_contextual_reply")
        self.assertEqual(contract["target_role"], "judge")

    def test_simple_chat_stays_on_fast_model_with_prior_context(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="hello",
            answer_model="fast",
            confidence=0.9,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        models = get_model_roles()

        model = _pick_chat_response_model(
            message="hello",
            intent=decision,
            self_query=self_query,
            prior_context="USER: previous architecture discussion",
            models=models,
        )

        self.assertEqual(model, models["fast"])

    def test_build_desktop_action_tool_request_marks_policy_approved(self) -> None:
        plan = route_desktop_action("mo youtube")

        request = _build_desktop_action_tool_request(plan)

        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")
        self.assertTrue(request.policy_approved)

    def test_format_desktop_action_response_for_blocked_folder(self) -> None:
        plan = route_desktop_action('open "D:\\\\missing-folder-for-test"')

        content = _format_desktop_action_response(
            plan,
            {
                "status": "blocked",
                "detail": "Folder does not exist.",
            },
        )

        self.assertIn("Khong the thuc hien", content)
        self.assertIn("missing-folder-for-test", content)

    def test_build_desktop_action_tool_request_for_workspace_file(self) -> None:
        plan = route_desktop_action('open "pyproject.toml"')

        request = _build_desktop_action_tool_request(plan)

        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "gui")
        self.assertEqual(request.action, "open_path")
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_focus_window(self) -> None:
        plan = route_desktop_action('focus "Facebook"')

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "focus_window")
        self.assertEqual(plan.adapter_name, "gui")
        self.assertEqual(plan.action, "activate_window")
        self.assertTrue(plan.auto_execute)
        self.assertIsNotNone(request)
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_type_text_requires_confirmation(self) -> None:
        plan = route_desktop_action('type "hello world" into "Facebook"')

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "type_window_text")
        self.assertEqual(plan.adapter_name, "gui")
        self.assertEqual(plan.action, "send_keys")
        self.assertFalse(plan.auto_execute)
        self.assertEqual(plan.parameters["keys"], "hello world")
        self.assertEqual(plan.parameters["window_title"], "Facebook")
        self.assertIsNotNone(request)
        self.assertFalse(request.policy_approved)

    def test_route_desktop_action_click_text_requires_confirmation(self) -> None:
        plan = route_desktop_action('click "Create new account" in "Facebook"')

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "click_window_label")
        self.assertEqual(plan.adapter_name, "browser_session")
        self.assertEqual(plan.action, "click_text")
        self.assertFalse(plan.auto_execute)
        self.assertEqual(plan.target, "Create new account")
        self.assertEqual(plan.parameters["window_title_hint"], "Facebook")
        self.assertIsNotNone(request)
        self.assertFalse(request.policy_approved)

    def test_control_for_desktop_action_clears_pending_gate_metadata(self) -> None:
        plan = route_desktop_action("open workspace")

        control = _control_for_desktop_action(
            {
                "control_mode": "critical",
                "action": "confirm_required",
                "execution_query": None,
                "response_override": "confirm first",
                "pending_action": {"summary": "open workspace"},
            },
            plan,
        )

        self.assertEqual(control["control_mode"], "chat")
        self.assertEqual(control["action"], "desktop_action")
        self.assertIsNone(control["pending_action"])


class OrchestratorSelfModelPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_run_turn_saves_navigation_destination_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: luu https://hhpanda.st/ la hhpanda"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = NavigationSaveRequest(
            title="hhpanda",
            target="https://hhpanda.st/",
            aliases=("hhpanda",),
        )
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.upsert_destination.return_value = NavigationSaveResult(
            operation="created",
            destination=NavigationDestination(
                id="hhpanda",
                type="web",
                title="hhpanda",
                aliases=("hhpanda",),
                target="https://hhpanda.st/",
                open_strategy="browser_session",
            ),
            path="runtime/data/external_brain/user/navigation/destinations.json",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.analyze_intent",
                    new=AsyncMock(return_value=IntentDecision(
                        mode="chat",
                        intent="general_chat",
                        complexity="low",
                        needs_knowledge=False,
                        needs_execution=False,
                        refined_query="unused",
                        answer_model="fast",
                        confidence=0.1,
                    )),
                ) as analyze:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("luu https://hhpanda.st/ la hhpanda")

        self.assertEqual(result["model"], "navigation_memory")
        self.assertEqual(result["action"], "save_navigation_destination")
        self.assertEqual(result["navigation_memory"]["operation"], "created")
        self.assertEqual(result["navigation_memory"]["target"], "https://hhpanda.st/")
        self.assertIn("hhpanda.st", result["content"])
        self.assertEqual(analyze.await_count, 0)
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_reads_navigation_destination_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: doc panda test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="read",
            title="HHPanda",
            target="https://hhpanda.st/",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "completed",
                        "detail": "Browser fetch completed.",
                        "output": {
                            "evidence": {
                                "source": "https://hhpanda.st/",
                                "title": "HHPanda",
                                "snippet": "Trang mau de test.",
                                "content_text": "Trang mau de test noi dung day du.",
                            }
                        },
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("doc panda test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertEqual(result["navigation_read"]["operation"], "read")
        self.assertEqual(result["model"], "browser_fetch")
        self.assertIn("Trang mau de test", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_summarizes_navigation_destination_with_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: tom tat panda test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="summarize",
            title="HHPanda",
            target="https://hhpanda.st/",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "completed",
                        "detail": "Browser fetch completed.",
                        "output": {
                            "evidence": {
                                "source": "https://hhpanda.st/",
                                "title": "HHPanda",
                                "snippet": "Trang mau de test.",
                                "content_text": "Noi dung day du cua trang de tom tat.",
                            }
                        },
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="Tom tat mau"),
                    ) as generate:
                        result = await run_turn("tom tat panda test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertEqual(result["navigation_read"]["operation"], "summarize")
        self.assertEqual(result["content"], "Tom tat mau")
        self.assertEqual(generate.await_count, 1)
        execute.assert_called_once()

    async def test_run_turn_uses_visual_fallback_when_fetch_fails(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: doc panda test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="read",
            title="HHPanda",
            target="https://hhpanda.st/",
            open_strategy="web_browser",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    side_effect=[
                        {
                            "status": "failed",
                            "detail": "Browser fetch failed: Forbidden",
                            "output": {},
                        },
                        {
                            "status": "completed",
                            "detail": "Browser session observation completed.",
                            "output": {
                                "evidence": {
                                    "target": "https://hhpanda.st/",
                                    "summary": "Trang dang hien thi giao dien HHPanda.",
                                    "visible_text": "HHPanda home page.",
                                    "model": "vision-model",
                                }
                            },
                        },
                    ],
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("doc panda test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertTrue(result["navigation_read"]["browser_session_used"])
        self.assertTrue(result["navigation_read"]["visual_fallback_used"])
        self.assertIn("HHPanda", result["content"])
        self.assertEqual(result["model"], "vision-model")
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(execute.call_count, 2)

    async def test_run_turn_summarizes_browser_session_destination_with_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: tom tat facebook test"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.return_value = SimpleNamespace(
            operation="summarize",
            title="Facebook",
            target="https://www.facebook.com/test-page",
            open_strategy="browser_session",
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "completed",
                        "detail": "Browser session observation completed.",
                        "output": {
                            "evidence": {
                                "target": "https://www.facebook.com/test-page",
                                "summary": "Trang Facebook cua test page dang hien thi.",
                                "visible_text": "Facebook Test Page. About. Posts.",
                                "key_points": ["Facebook Test Page", "Posts"],
                                "page_hint": "Facebook",
                                "model": "vision-model",
                            }
                        },
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="Tom tat tu browser session"),
                    ) as generate:
                        result = await run_turn("tom tat facebook test")

        self.assertEqual(result["action"], "read_navigation_destination")
        self.assertTrue(result["navigation_read"]["browser_session_used"])
        self.assertEqual(result["content"], "Tom tat tu browser session")
        self.assertEqual(generate.await_count, 1)
        execute.assert_called_once()

    async def test_run_turn_executes_navigation_interaction_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: dien Email = demo@example.com tren facebook"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_interaction_request.return_value = SimpleNamespace(
            operation="fill",
            label="Email",
            value="demo@example.com",
            title="Facebook",
            target="https://www.facebook.com/",
            submit=False,
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    return_value={
                        "status": "completed",
                        "detail": "GUI key sequence sent.",
                        "output": {
                            "evidence": {
                                "window_title": "Facebook",
                                "label": "Email",
                                "value": "demo@example.com",
                                "post_action": {
                                    "observed": True,
                                    "ui_changed": True,
                                    "summary": "O email da duoc dien.",
                                },
                            }
                        },
                    },
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("dien Email = demo@example.com tren facebook")

        self.assertEqual(result["action"], "interact_navigation_destination")
        self.assertEqual(result["model"], "browser_session")
        self.assertEqual(result["navigation_interaction"]["operation"], "fill")
        self.assertEqual(result["navigation_interaction"]["label"], "Email")
        self.assertEqual(result["navigation_interaction"]["target"], "https://www.facebook.com/")
        self.assertTrue(result["navigation_interaction"]["post_action_observed"])
        self.assertTrue(result["navigation_interaction"]["ui_changed"])
        self.assertIn("Email", result["content"])
        self.assertIn("Giao dien da thay doi", result["content"])
        self.assertEqual(generate.await_count, 0)
        execute.assert_called_once()

    async def test_run_turn_executes_navigation_workflow_without_llm(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo facebook roi dien Email = demo@example.com"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = (
            "mo facebook",
            "dien Email = demo@example.com",
        )
        fake_navigation.parse_interaction_request.side_effect = lambda clause, **_: (
            SimpleNamespace(
                operation="fill",
                label="Email",
                value="demo@example.com",
                title="",
                target=None,
                submit=False,
            )
            if clause == "dien Email = demo@example.com"
            else None
        )
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    side_effect=[
                        {
                            "status": "completed",
                            "detail": "Browser open completed.",
                            "output": {"evidence": {"url": "https://www.facebook.com"}},
                        },
                        {
                            "status": "completed",
                            "detail": "GUI key sequence sent.",
                            "output": {
                                "evidence": {
                                    "window_title": "Facebook",
                                    "label": "Email",
                                    "value": "demo@example.com",
                                    "post_action": {
                                        "observed": True,
                                        "ui_changed": True,
                                    },
                                }
                            },
                        },
                    ],
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("mo facebook roi dien Email = demo@example.com")

        self.assertEqual(result["action"], "navigation_workflow")
        self.assertEqual(result["model"], "navigation_workflow")
        self.assertEqual(result["navigation_workflow"]["step_count"], 2)
        self.assertEqual(result["navigation_workflow"]["completed_steps"], 2)
        self.assertIsNone(result["navigation_workflow"]["stopped_at_step"])
        self.assertEqual(result["navigation_workflow"]["steps"][0]["kind"], "desktop")
        self.assertEqual(result["navigation_workflow"]["steps"][1]["kind"], "interaction")
        self.assertIn("Da mo trinh duyet toi `https://www.facebook.com`.", result["content"])
        self.assertIn("Da dien truong `Email`", result["content"])
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(execute.call_count, 2)

    async def test_run_turn_stops_navigation_workflow_on_failed_interaction(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo facebook roi click Create new account"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = (
            "mo facebook",
            "click Create new account",
        )
        fake_navigation.parse_interaction_request.side_effect = lambda clause, **_: (
            SimpleNamespace(
                operation="click",
                label="Create new account",
                title="Facebook",
                target="https://www.facebook.com/",
            )
            if clause == "click Create new account"
            else None
        )
        fake_navigation.parse_read_request.return_value = None

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    side_effect=[
                        {
                            "status": "completed",
                            "detail": "Browser open completed.",
                            "output": {"evidence": {"url": "https://www.facebook.com"}},
                        },
                        {
                            "status": "blocked",
                            "detail": "Could not find visible control.",
                            "output": {"evidence": {}},
                        },
                    ],
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="should not be used"),
                    ) as generate:
                        result = await run_turn("mo facebook roi click Create new account")

        self.assertEqual(result["action"], "navigation_workflow")
        self.assertEqual(result["navigation_workflow"]["step_count"], 2)
        self.assertEqual(result["navigation_workflow"]["completed_steps"], 1)
        self.assertEqual(result["navigation_workflow"]["stopped_at_step"], 2)
        self.assertEqual(result["navigation_workflow"]["status"], "blocked")
        self.assertIn("Workflow dung tai buoc 2.", result["content"])
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(execute.call_count, 2)

    async def test_run_turn_summarizes_navigation_workflow_read_step(self) -> None:
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: mo facebook roi tom tat facebook"]
        fake_history.save = Mock()
        fake_navigation = Mock()
        fake_navigation.parse_save_request.return_value = None
        fake_navigation.parse_workflow_clauses.return_value = (
            "mo facebook",
            "tom tat facebook",
        )
        fake_navigation.parse_interaction_request.return_value = None
        fake_navigation.parse_read_request.side_effect = lambda clause, **_: (
            SimpleNamespace(
                operation="summarize",
                title="Facebook",
                target="https://www.facebook.com/",
                open_strategy="browser_session",
            )
            if clause == "tom tat facebook"
            else None
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.NavigationMemory", return_value=fake_navigation):
                with patch(
                    "ecosystem.runtime.orchestrator.ToolActionManager.execute",
                    side_effect=[
                        {
                            "status": "completed",
                            "detail": "Browser open completed.",
                            "output": {"evidence": {"url": "https://www.facebook.com"}},
                        },
                        {
                            "status": "completed",
                            "detail": "Browser session observation completed.",
                            "output": {
                                "evidence": {
                                    "target": "https://www.facebook.com/",
                                    "summary": "Trang Facebook dang hien thi giao dien feed.",
                                    "visible_text": "Facebook. News Feed.",
                                    "model": "vision-model",
                                }
                            },
                        },
                    ],
                ) as execute:
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="Tom tat workflow"),
                    ) as generate:
                        result = await run_turn("mo facebook roi tom tat facebook")

        self.assertEqual(result["action"], "navigation_workflow")
        self.assertEqual(result["navigation_workflow"]["step_count"], 2)
        self.assertEqual(result["navigation_workflow"]["completed_steps"], 2)
        self.assertEqual(result["navigation_workflow"]["steps"][1]["kind"], "read")
        self.assertTrue(result["navigation_workflow"]["steps"][1]["browser_session_used"])
        self.assertIn("Tom tat workflow", result["content"])
        self.assertEqual(generate.await_count, 1)
        self.assertEqual(execute.call_count, 2)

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

    async def test_run_turn_short_circuits_direct_self_model_answer(self) -> None:
        self_query = SelfQueryDecision(
            activated=True,
            query_type="implementation_query",
            claim_label="verified_from_code",
            confidence=0.95,
            source_labels=["verified_from_code"],
            matched_items=["/chat", "apps/api.py"],
            facts=[
                {
                    "artifact": "route",
                    "path": "/chat",
                    "methods": ["POST"],
                    "handler": "chat",
                    "owner_path": "apps/api.py",
                    "line": 312,
                }
            ],
            context="[VERIFIED_FROM_CODE]\npath=/chat\nowner_path=apps/api.py",
        )

        analyze = AsyncMock()
        with patch("ecosystem.runtime.orchestrator.analyze_intent", new=analyze):
            with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                with patch(
                    "ecosystem.runtime.orchestrator.LLMClient.generate",
                    new=AsyncMock(return_value="stub response"),
                ) as generate:
                    result = await run_turn("route /chat nam o dau")

        self.assertEqual(result["model"], "self_model_direct")
        self.assertIn("apps/api.py:312", result["content"])
        self.assertEqual(generate.await_count, 0)
        self.assertEqual(analyze.await_count, 0)

    async def test_run_turn_does_not_self_model_override_external_benchmark_task(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="external_benchmark_task",
            complexity="high",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="SWE-bench Verified external repo task",
            answer_model="reasoning",
            confidence=0.9,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: benchmark external repo"]
        fake_history.save = Mock()
        message = (
            "BENCHMARK_MODE: external_repo_task\n"
            "Standard benchmark smoke: SWE-bench Verified.\n"
            "Repository: astropy/astropy\n"
            "Instance: astropy__astropy-12907\n"
            "Issue:\n"
            "Modeling's separability_matrix fails for astropy/modeling/separable.py"
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch(
                    "ecosystem.runtime.orchestrator.LLMClient.generate",
                    new=AsyncMock(return_value="external benchmark response"),
                ) as generate:
                    result = await run_turn(message)

        self.assertEqual(result["content"], "external benchmark response")
        self.assertNotEqual(result["model"], "self_model_direct")
        self.assertIsNone(result["self_query_type"])
        self.assertEqual(analyze.await_count, 1)
        self.assertEqual(generate.await_count, 1)

    async def test_run_turn_terminal_benchmark_task_generates_text_without_critical_gate(self) -> None:
        decision = IntentDecision(
            mode="execute",
            intent="terminal_bench_task",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="pwd && ls",
            answer_model="reasoning",
            confidence=0.9,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: terminal bench task"]
        fake_history.save = Mock()
        message = (
            "BENCHMARK_MODE: terminal_bench_task\n"
            "Terminal-Bench task adapter for JARVIS.\n"
            "You are acting inside a Terminal-Bench sandbox.\n"
            "Respond with the shell-oriented plan or command sequence needed for the task.\n\n"
            "[TASK]\nPrint the current working directory, then list files."
        )

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch(
                    "ecosystem.runtime.orchestrator.LLMClient.generate",
                    new=AsyncMock(return_value="pwd\nls"),
                ) as generate:
                    result = await run_turn(message)

        self.assertEqual(result["content"], "pwd\nls")
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "answer")
        self.assertNotEqual(result["model"], "control_gate")
        self.assertEqual(generate.await_count, 1)

    async def test_run_turn_injects_documentation_self_model_context_into_prompt(self) -> None:
        self_query = SelfQueryDecision(
            activated=True,
            query_type="documentation_query",
            claim_label="verified_from_code",
            confidence=0.95,
            source_labels=["verified_from_code"],
            matched_items=["docs/ARCHITECTURE.md"],
            facts=[
                {
                    "artifact": "documentation",
                    "path": "docs/ARCHITECTURE.md",
                    "excerpt": "# Architecture",
                }
            ],
            context="[VERIFIED_FROM_CODE]\nartifact=documentation\npath=docs/ARCHITECTURE.md\nexists=true",
        )

        analyze = AsyncMock(
            return_value=IntentDecision(
                mode="plan",
                intent="document_review",
                complexity="medium",
                needs_knowledge=True,
                needs_execution=False,
                refined_query="docs/ARCHITECTURE.md",
                answer_model="reasoning",
                confidence=0.8,
            )
        )
        with patch("ecosystem.runtime.orchestrator.analyze_intent", new=analyze):
            with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="stub response"),
                        ) as generate:
                            result = await run_turn("doc architecture.md danh gia giup toi")

        self.assertEqual(result["content"], "stub response")
        prompt = generate.await_args.kwargs["system_prompt"]
        self.assertIn("[SELF_MODEL_CONTEXT]", prompt)
        self.assertIn("verified_from_code", prompt)
        self.assertIn("docs/ARCHITECTURE.md", prompt)
        self.assertEqual(analyze.await_count, 1)

    async def test_run_turn_prefers_fast_model_for_non_knowledge_chat(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="hello",
            answer_model="reasoning",
            confidence=0.6,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hello"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("hello")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(result["model"], get_model_roles()["fast"])
        self.assertEqual(generate.await_args.kwargs["model"], get_model_roles()["fast"])
        self.assertNotIn("keep_alive", generate.await_args.kwargs)

    async def test_run_turn_uses_reasoning_model_when_prior_chat_context_exists(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ok vay tiep di",
            answer_model="fast",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = [
            "ASSISTANT: Da xong buoc prove-out.\nUSER: ok",
            "ASSISTANT: Da xong buoc prove-out.\nUSER: ok\nUSER: ok vay tiep di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("ok vay tiep di")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(result["model"], get_model_roles()["reasoning"])
        self.assertEqual(generate.await_args.kwargs["model"], get_model_roles()["reasoning"])

    async def test_run_turn_holds_confirmation_without_pending_action(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ok ban lam di",
            answer_model="fast",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ok ban lam di"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("ok ban lam di")

        self.assertEqual(result["model"], "control_gate")
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "answer")
        self.assertIn("chua co hanh dong cu the nao dang cho xac nhan", result["content"])
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_executes_lab_for_pending_experiment_confirmation(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ok ban lam di",
            answer_model="fast",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {
                "role": "assistant",
                "content": "Neu dong y minh se chay test crawler trong LAB.",
                "meta": {
                    "pending_action": {
                        "summary": "chay test crawler trong LAB",
                        "control_mode": "experiment",
                        "intent": "lab_test",
                    }
                },
            }
        ]
        fake_history.get_recent.side_effect = [
            "ASSISTANT: Neu dong y minh se chay test crawler trong LAB.",
            "ASSISTANT: Neu dong y minh se chay test crawler trong LAB.\nUSER: ok ban lam di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator._run_lab_loop_traced",
                        new=AsyncMock(return_value="lab done"),
                    ) as run_lab:
                        result = await run_turn("ok ban lam di")

        self.assertEqual(result["control_mode"], "experiment")
        self.assertEqual(result["action"], "execute_in_lab")
        self.assertEqual(result["content"], "lab done")
        run_lab.assert_awaited_once()
        self.assertEqual(run_lab.await_args.args[0], "chay test crawler trong LAB")

    async def test_run_turn_executes_lab_for_direct_vietnamese_experiment_request(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="lab_test",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="hãy test crawler mới trong LAB",
            answer_model="reasoning",
            confidence=0.84,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hãy test crawler mới trong LAB"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator._run_lab_loop_traced",
                        new=AsyncMock(return_value="lab done"),
                    ) as run_lab:
                        result = await run_turn("hãy test crawler mới trong LAB")

        self.assertEqual(result["control_mode"], "experiment")
        self.assertEqual(result["action"], "execute_in_lab")
        run_lab.assert_awaited_once()

    async def test_run_turn_holds_direct_vietnamese_critical_request_for_confirmation(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="sửa orchestrator chính giúp tôi",
            answer_model="reasoning",
            confidence=0.72,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: sửa orchestrator chính giúp tôi"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("sửa orchestrator chính giúp tôi")

        self.assertEqual(result["control_mode"], "critical")
        self.assertEqual(result["action"], "confirm_required")
        self.assertIn("Hay xac nhan ro hanh dong can lam", result["content"])
        self.assertEqual(generate.await_count, 1)
        self.assertFalse(result["reasoning_advisory"]["used"])

    async def test_run_turn_keeps_critical_gate_when_deep_advisory_succeeds(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="sua orchestrator chinh giup toi",
            answer_model="reasoning",
            confidence=0.72,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: sua orchestrator chinh giup toi"]
        fake_history.save = Mock()

        advisory_json = (
            '{"summary":"kiem tra gate truoc khi sua runtime",'
            '"findings":["critical request must not execute directly"],'
            '"recommended_next_step":"ask for explicit scoped confirmation",'
            '"answer_style":"careful"}'
        )
        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value=advisory_json),
                    ) as generate:
                        result = await run_turn("sua orchestrator chinh giup toi")

        self.assertEqual(result["model"], "control_gate")
        self.assertEqual(result["control_mode"], "critical")
        self.assertEqual(result["action"], "confirm_required")
        self.assertTrue(result["reasoning_advisory"]["used"])
        self.assertIn("Phan tich bo sung", result["content"])
        self.assertIn("ask for explicit scoped confirmation", result["content"])
        self.assertEqual(generate.await_count, 1)

    async def test_run_turn_expands_short_contextual_reply_for_generation_and_retrieval(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="news_search",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="co",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "hay tim tin tuc moi ve AI xem nao"},
            {"role": "assistant", "content": "Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?",
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?\nUSER: co",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.KnowledgeBase.build_context",
                        return_value="knowledge context",
                    ) as build_context:
                        with patch(
                            "ecosystem.runtime.orchestrator.KnowledgeBase.search",
                            return_value=[],
                        ) as search:
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="stub response"),
                            ) as generate:
                                result = await run_turn("co")

        self.assertEqual(result["model"], "grounding_guard")
        self.assertIn("khong co feed news real-time", result["content"])
        self.assertEqual(build_context.call_args.args[0], "hay tim tin tuc moi ve AI xem nao")
        self.assertEqual(search.call_args.args[0], "hay tim tin tuc moi ve AI xem nao")
        self.assertEqual(generate.await_count, 1)
        self.assertFalse(result["reasoning_advisory"]["used"])

    async def test_run_turn_expands_short_contextual_reply_for_intent_analysis(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="news_search",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="hay tim tin tuc moi ve AI xem nao",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "hay tim tin tuc moi ve AI xem nao"},
            {"role": "assistant", "content": "Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?",
            "USER: hay tim tin tuc moi ve AI xem nao\nASSISTANT: Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?\nUSER: co",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="stub response"),
                            ):
                                result = await run_turn("co")

        self.assertEqual(result["intent"], "news_search")
        self.assertEqual(analyze.await_args.args[0], "co")
        self.assertIn("hay tim tin tuc moi ve AI xem nao", analyze.await_args.args[2])
        self.assertIn("Ban co muon toi thuc hien quy trinh truy xuat ngay bay gio khong?", analyze.await_args.args[2])

    async def test_run_turn_expands_continue_reply_for_intent_analysis(self) -> None:
        decision = IntentDecision(
            mode="plan",
            intent="continue_document_review",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="doc architecture.md va danh gia diem manh diem yeu",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
            {"role": "assistant", "content": "Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?",
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?\nUSER: tiep di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="stub response"),
                            ):
                                result = await run_turn("tiep di")

        self.assertEqual(result["intent"], "continue_document_review")
        self.assertEqual(analyze.await_args.args[0], "tiep di")
        self.assertIn("doc architecture.md va danh gia diem manh diem yeu", analyze.await_args.args[2])
        self.assertIn("Ban muon toi tiep tuc khong?", analyze.await_args.args[2])

    async def test_run_turn_does_not_gate_continue_reply_without_pending_action(self) -> None:
        decision = IntentDecision(
            mode="general_chat" if False else "chat",
            intent="general_chat",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="tiep di",
            answer_model="reasoning",
            confidence=0.7,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = [
            {"role": "user", "content": "doc architecture.md va danh gia diem manh diem yeu"},
            {"role": "assistant", "content": "Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?"},
        ]
        fake_history.get_recent.side_effect = [
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?",
            "USER: doc architecture.md va danh gia diem manh diem yeu\nASSISTANT: Toi da tom tat xong phan dau. Ban muon toi tiep tuc khong?\nUSER: tiep di",
        ]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ) as generate:
                        result = await run_turn("tiep di")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(result["model"], get_model_roles()["reasoning"])
        self.assertEqual(result["control_mode"], "chat")
        self.assertEqual(result["action"], "answer")
        self.assertIn("continue the previous discussion or action", generate.await_args.args[0].lower())

    async def test_run_turn_skips_graph_context_for_plain_research_answer(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="news_search",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="tin AI moi nhat",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hay tim tin tuc moi ve AI xem nao"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch("ecosystem.runtime.orchestrator._build_graph_context", return_value="graph context") as graph_ctx:
                                with patch(
                                    "ecosystem.runtime.orchestrator.LLMClient.generate",
                                    new=AsyncMock(return_value="stub response"),
                                ) as generate:
                                    result = await run_turn("hay tim tin tuc moi ve AI xem nao")

        self.assertEqual(result["model"], "grounding_guard")
        self.assertIn("khong co feed news real-time", result["content"])
        self.assertEqual(graph_ctx.call_count, 0)
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_blocks_unverified_live_news_answer_without_local_evidence(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="search_ai_news_today",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="tin AI hom nay",
            answer_model="reasoning",
            confidence=0.86,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: hom nay co tin gi moi ve ai khong"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value=""):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="stub response"),
                            ) as generate:
                                result = await run_turn("hom nay co tin gi moi ve ai khong")

        self.assertEqual(result["model"], "grounding_guard")
        self.assertIn("khong co feed news real-time", result["content"])
        self.assertIn("khong tu tong hop tin moi", result["content"])
        self.assertEqual(generate.await_count, 0)

    async def test_run_turn_blocks_unverified_live_news_answer_even_when_generic_context_exists(self) -> None:
        decision = IntentDecision(
            mode="research",
            intent="search_ai_news_today",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="ban hay tim cho toi 5 tin moi ve ai trong hom nay",
            answer_model="reasoning",
            confidence=0.9,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ban hay tim cho toi 5 tin moi ve ai trong hom nay"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="generic ai context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="stub response"),
                            ) as generate:
                                with patch("ecosystem.runtime.orchestrator.trace_scope", return_value=nullcontext({})):
                                    with patch("ecosystem.runtime.orchestrator.emit_event") as emit:
                                        result = await run_turn("ban hay tim cho toi 5 tin moi ve ai trong hom nay")

        self.assertEqual(result["model"], "grounding_guard")
        self.assertIn("khong co feed news real-time", result["content"])
        self.assertEqual(generate.await_count, 0)
        emitted_steps = [
            call.args[1].get("step")
            for call in emit.call_args_list
            if call.args and call.args[0] == "progress"
        ]
        self.assertIn("REASONING", emitted_steps)

    async def test_run_turn_does_not_let_documentation_self_query_override_intent(self) -> None:
        decision = IntentDecision(
            mode="plan",
            intent="document_review",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="docs/ARCHITECTURE.md",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=True,
            query_type="documentation_query",
            claim_label="verified_from_code",
            confidence=0.92,
            source_labels=["verified_from_code"],
            matched_items=["docs/ARCHITECTURE.md"],
            facts=[{"artifact": "documentation", "path": "docs/ARCHITECTURE.md", "excerpt": "# Architecture"}],
            context="[SELF_MODEL_ROUTING]\nquery_type=documentation_query\n\n[VERIFIED_FROM_CODE]\nartifact=documentation\npath=docs/ARCHITECTURE.md\nexists=true",
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: doc architecture.md"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch("ecosystem.runtime.orchestrator.KnowledgeBase.build_context", return_value="knowledge context"):
                        with patch("ecosystem.runtime.orchestrator.KnowledgeBase.search", return_value=[]):
                            with patch(
                                "ecosystem.runtime.orchestrator.LLMClient.generate",
                                new=AsyncMock(return_value="stub response"),
                            ) as generate:
                                result = await run_turn("doc architecture.md danh gia giup toi")

        self.assertEqual(result["intent"], "document_review")
        self.assertEqual(analyze.await_count, 1)
        self.assertIn("[SELF_MODEL_CONTEXT]", generate.await_args.kwargs["system_prompt"])
        self.assertIn("docs/ARCHITECTURE.md", generate.await_args.kwargs["system_prompt"])

    async def test_run_turn_unknown_self_query_falls_back_to_intent_router(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="self_reflection",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ban co nhin thay ban than ban khong",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=True,
            query_type="implementation_query",
            claim_label="unknown_needs_inspection",
            confidence=0.42,
            source_labels=["verified_from_code"],
            matched_items=[],
            facts=[],
            context="[UNKNOWN_NEEDS_INSPECTION]\ndetail=no match",
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ban co nhin thay ban than ban khong"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)) as analyze:
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(return_value="stub response"),
                    ):
                        result = await run_turn("ban co nhin thay ban than ban khong")

        self.assertEqual(result["intent"], "self_reflection")
        self.assertEqual(analyze.await_count, 1)

    async def test_run_turn_injects_self_understanding_context_for_identity_queries(self) -> None:
        decision = IntentDecision(
            mode="chat",
            intent="self_reflection",
            complexity="medium",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="ban la ai va ban lam duoc gi",
            answer_model="reasoning",
            confidence=0.8,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="non_self_query",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: ban la ai va ban lam duoc gi"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.SelfProfileBuilder.render_context",
                        return_value="[SELF_UNDERSTANDING_CONTEXT]\nidentity=jarvis\ncore_capabilities=chat_turn_orchestration",
                    ):
                        with patch(
                            "ecosystem.runtime.orchestrator.LLMClient.generate",
                            new=AsyncMock(return_value="stub response"),
                        ) as generate:
                            result = await run_turn("ban la ai va ban lam duoc gi")

        self.assertEqual(result["content"], "stub response")
        prompt = generate.await_args.kwargs["system_prompt"]
        self.assertIn("[SELF_MODEL_CONTEXT]", prompt)
        self.assertIn("[SELF_UNDERSTANDING_CONTEXT]", prompt)
        self.assertIn("core_capabilities=chat_turn_orchestration", prompt)

    async def test_run_turn_uses_deep_reasoning_advisory_metadata(self) -> None:
        decision = IntentDecision(
            mode="plan",
            intent="architecture_planning",
            complexity="high",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="uu tien nang cap kien truc",
            answer_model="reasoning",
            confidence=0.82,
        )
        self_query = SelfQueryDecision(
            activated=False,
            query_type="",
            claim_label="unknown_needs_inspection",
            confidence=0.0,
        )
        fake_history = Mock()
        fake_history.list_recent.return_value = []
        fake_history.get_recent.side_effect = ["", "USER: uu tien nang cap kien truc nao truoc"]
        fake_history.save = Mock()

        with patch("ecosystem.runtime.orchestrator._get_history", return_value=fake_history):
            with patch("ecosystem.runtime.orchestrator.analyze_intent", new=AsyncMock(return_value=decision)):
                with patch("ecosystem.runtime.orchestrator.SelfQueryRouter.route", return_value=self_query):
                    with patch(
                        "ecosystem.runtime.orchestrator.LLMClient.generate",
                        new=AsyncMock(
                            side_effect=[
                                '{"summary":"uu tien runtime safety","findings":["control gate must stay deterministic"],"recommended_next_step":"answer with tradeoffs","answer_style":"direct"}',
                                "stub response",
                            ]
                        ),
                    ) as generate:
                        with patch("ecosystem.runtime.orchestrator.emit_event") as emit:
                            result = await run_turn("uu tien nang cap kien truc nao truoc")

        self.assertEqual(result["content"], "stub response")
        self.assertEqual(generate.await_count, 2)
        self.assertTrue(result["reasoning_escalation"]["should_escalate"])
        self.assertEqual(result["reasoning_escalation"]["reason"], "strategic_reasoning")
        self.assertTrue(result["reasoning_advisory"]["used"])
        self.assertEqual(result["reasoning_advisory"]["advisory"]["summary"], "uu tien runtime safety")
        response_prompt = generate.await_args.kwargs["system_prompt"]
        self.assertIn("[DEEP_REASONING_ADVISORY]", response_prompt)
        self.assertIn("control gate must stay deterministic", response_prompt)
        saved_meta = fake_history.save.call_args_list[-1].kwargs["meta"]
        self.assertTrue(saved_meta["reasoning_would_escalate"])
        self.assertTrue(saved_meta["reasoning_advisory_used"])
        escalation_events = [
            call.args[1]
            for call in emit.call_args_list
            if call.args and call.args[0] == "reasoning_escalation_scored"
        ]
        self.assertEqual(len(escalation_events), 1)
        self.assertTrue(escalation_events[0]["reasoning_would_escalate"])
        self.assertTrue(escalation_events[0]["reasoning_advisory_used"])


if __name__ == "__main__":
    unittest.main()
