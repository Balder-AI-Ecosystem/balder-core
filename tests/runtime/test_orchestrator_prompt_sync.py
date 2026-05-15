import json
import unittest
from unittest.mock import patch

from ecosystem.config import get_settings
from ecosystem.kernel.intent import IntentDecision
from ecosystem.intelligence.llm_serving import get_model_roles
from ecosystem.intelligence.self_model import SelfQueryDecision
from ecosystem.runtime.kernel_router import embed_inline_context_for_gemma4, tighten_generation_message_for_gemma4
from ecosystem.runtime.orchestrator import (
    _build_desktop_action_tool_request,
    _build_system_prompt,
    _control_for_desktop_action,
    _format_desktop_action_response,
    _merge_context,
    _pick_chat_response_model,
    _should_escalate_reasoning,
)
from ecosystem.domains.desktop import route_desktop_action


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

    def test_tighten_generation_message_for_gemma4_short_followup(self) -> None:
        intent = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="the nao",
            answer_model="fast",
            confidence=0.9,
        )
        raw = "The nao?"
        out = tighten_generation_message_for_gemma4(
            user_message=raw,
            generation_message=raw,
            model="gemma4:26b-moe-iq3xs",
            intent=intent,
        )
        self.assertIn("BRIEF_VI:", out)
        self.assertTrue(out.startswith(raw))

    def test_tighten_generation_message_skips_non_gemma4(self) -> None:
        intent = IntentDecision(
            mode="chat",
            intent="general_chat",
            complexity="low",
            needs_knowledge=False,
            needs_execution=False,
            refined_query="the nao",
            answer_model="fast",
            confidence=0.9,
        )
        raw = "The nao?"
        out = tighten_generation_message_for_gemma4(
            user_message=raw,
            generation_message=raw,
            model="qwen2.5:latest",
            intent=intent,
        )
        self.assertEqual(out, raw)

    def test_tighten_generation_message_skips_research_mode(self) -> None:
        intent = IntentDecision(
            mode="research",
            intent="external_research",
            complexity="high",
            needs_knowledge=True,
            needs_execution=False,
            refined_query="paper",
            answer_model="reasoning",
            confidence=0.9,
        )
        raw = "The nao?"
        out = tighten_generation_message_for_gemma4(
            user_message=raw,
            generation_message=raw,
            model="gemma4:test",
            intent=intent,
        )
        self.assertEqual(out, raw)

    def test_embed_inline_context_for_gemma4_moves_sections_into_prompt(self) -> None:
        sys_prompt = (
            "Base instructions.\n"
            "\n[KNOWLEDGE_CONTEXT]\n"
            "Gemma4 26b supports 32K context\n"
            "\n[SELF_MODEL_CONTEXT]\n"
            "identity=jarvis\n"
            "\n[GRAPH_CONTEXT]\n"
            "node: orchestrator -> turn_handlers\n"
            "\n[ANSWER_GROUNDING_CONTRACT]\n"
            "confidence=high"
        )
        gen_msg = "model nay ho tro bao nhieu token?"
        new_gen, new_sys = embed_inline_context_for_gemma4(
            generation_message=gen_msg,
            system_prompt=sys_prompt,
            model="gemma4:26b-moe-iq3xs",
        )
        self.assertEqual(new_sys, "")
        self.assertIn("[KNOWLEDGE_CONTEXT]", new_gen)
        self.assertIn("Gemma4 26b supports 32K context", new_gen)
        self.assertIn("[SELF_MODEL_CONTEXT]", new_gen)
        self.assertIn("[GRAPH_CONTEXT]", new_gen)
        self.assertIn("[GROUNDING]", new_gen)
        self.assertIn("[USER_MESSAGE]", new_gen)
        self.assertIn(gen_msg, new_gen)

    def test_embed_inline_context_for_gemma4_skips_non_gemma4(self) -> None:
        sys_prompt = "Some system prompt with [KNOWLEDGE_CONTEXT]\ndata here"
        gen_msg = "hello"
        new_gen, new_sys = embed_inline_context_for_gemma4(
            generation_message=gen_msg,
            system_prompt=sys_prompt,
            model="kimi-k2.5:cloud",
        )
        self.assertEqual(new_gen, gen_msg)
        self.assertEqual(new_sys, sys_prompt)

    def test_embed_inline_context_for_gemma4_injects_prior_context(self) -> None:
        sys_prompt = "\n[KNOWLEDGE_CONTEXT]\nsome data"
        gen_msg = "tiep"
        new_gen, new_sys = embed_inline_context_for_gemma4(
            generation_message=gen_msg,
            system_prompt=sys_prompt,
            model="gemma4:26b-moe-iq3xs",
            raw_prior_context="USER: compare GPT-4o vs Gemma4\nASSISTANT: GPT-4o stronger reasoning...",
        )
        self.assertEqual(new_sys, "")
        self.assertIn("[RECENT_CONTEXT]", new_gen)
        self.assertIn("compare GPT-4o vs Gemma4", new_gen)
        self.assertIn("[USER_MESSAGE]", new_gen)

    def test_embed_inline_context_for_gemma4_empty_system_prompt_passthrough(self) -> None:
        gen_msg = "hello there"
        new_gen, new_sys = embed_inline_context_for_gemma4(
            generation_message=gen_msg,
            system_prompt="",
            model="gemma4:26b-moe-iq3xs",
        )
        self.assertEqual(new_gen, gen_msg)
        self.assertEqual(new_sys, "")

    def test_build_desktop_action_tool_request_marks_policy_approved(self) -> None:
        plan = route_desktop_action("mo youtube")

        request = _build_desktop_action_tool_request(plan)

        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_prefers_active_browser_session_url_for_known_site(self) -> None:
        settings = get_settings()
        session_dir = settings.state_dir / "browser_extension"
        session_dir.mkdir(parents=True, exist_ok=True)
        session_path = session_dir / "session.json"
        original = session_path.read_bytes() if session_path.exists() else None
        try:
            session_path.write_text(
                json.dumps({"url": "https://www.facebook.com/groups/ai-viet-nam", "title": "Facebook"}, ensure_ascii=False),
                encoding="utf-8",
            )
            plan = route_desktop_action("mo facebook")
            self.assertTrue(plan.matched)
            self.assertEqual(plan.target, "https://www.facebook.com/groups/ai-viet-nam")
            self.assertIn("active browser session/profile", plan.detail)
        finally:
            if original is None:
                if session_path.exists():
                    session_path.unlink()
            else:
                session_path.write_bytes(original)

    def test_route_desktop_action_prefers_user_preferred_site_url(self) -> None:
        settings = get_settings()
        prefs_dir = settings.external_brain_dir / "user" / "preferences"
        prefs_dir.mkdir(parents=True, exist_ok=True)
        prefs_path = prefs_dir / "preferences.json"
        original = prefs_path.read_text(encoding="utf-8") if prefs_path.exists() else None
        try:
            prefs_path.write_text(
                json.dumps(
                    {
                        "preferred_sites": {
                            "drive": "https://drive.google.com/drive/u/0/my-drive",
                            "gmail": "https://mail.google.com/mail/u/0/#inbox",
                        }
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            plan = route_desktop_action("mo drive")
            self.assertTrue(plan.matched)
            self.assertEqual(plan.target, "https://drive.google.com/drive/u/0/my-drive")
            self.assertIn("user preferred_sites", plan.detail)
        finally:
            if original is None:
                if prefs_path.exists():
                    prefs_path.unlink()
            else:
                prefs_path.write_text(original, encoding="utf-8")

    def test_route_desktop_action_understands_soft_phrase_facebook_cua_minh(self) -> None:
        settings = get_settings()
        prefs_dir = settings.external_brain_dir / "user" / "preferences"
        prefs_dir.mkdir(parents=True, exist_ok=True)
        prefs_path = prefs_dir / "preferences.json"
        original = prefs_path.read_text(encoding="utf-8") if prefs_path.exists() else None
        try:
            prefs_path.write_text(
                json.dumps(
                    {
                        "preferred_sites": {
                            "facebook": "https://www.facebook.com/groups/ai-viet-nam",
                        }
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            plan = route_desktop_action("mo facebook cua minh")
            self.assertTrue(plan.matched)
            self.assertEqual(plan.target, "https://www.facebook.com/groups/ai-viet-nam")
            self.assertIn("Resolved natural preferred-site phrase", plan.detail)
        finally:
            if original is None:
                if prefs_path.exists():
                    prefs_path.unlink()
            else:
                prefs_path.write_text(original, encoding="utf-8")

    def test_route_desktop_action_understands_soft_phrase_email_chinh(self) -> None:
        settings = get_settings()
        prefs_dir = settings.external_brain_dir / "user" / "preferences"
        prefs_dir.mkdir(parents=True, exist_ok=True)
        prefs_path = prefs_dir / "preferences.json"
        original = prefs_path.read_text(encoding="utf-8") if prefs_path.exists() else None
        try:
            prefs_path.write_text(
                json.dumps(
                    {
                        "preferred_sites": {
                            "gmail": "https://mail.google.com/mail/u/0/#inbox",
                        }
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            plan = route_desktop_action("vao email chinh")
            self.assertTrue(plan.matched)
            self.assertEqual(plan.target, "https://mail.google.com/mail/u/0/#inbox")
        finally:
            if original is None:
                if prefs_path.exists():
                    prefs_path.unlink()
            else:
                prefs_path.write_text(original, encoding="utf-8")

    def test_route_desktop_action_understands_soft_phrase_drive_tai_khoan_chinh(self) -> None:
        settings = get_settings()
        prefs_dir = settings.external_brain_dir / "user" / "preferences"
        prefs_dir.mkdir(parents=True, exist_ok=True)
        prefs_path = prefs_dir / "preferences.json"
        original = prefs_path.read_text(encoding="utf-8") if prefs_path.exists() else None
        try:
            prefs_path.write_text(
                json.dumps(
                    {
                        "preferred_sites": {
                            "drive": "https://drive.google.com/drive/u/0/my-drive",
                        }
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            plan = route_desktop_action("mo drive tai khoan chinh")
            self.assertTrue(plan.matched)
            self.assertEqual(plan.target, "https://drive.google.com/drive/u/0/my-drive")
        finally:
            if original is None:
                if prefs_path.exists():
                    prefs_path.unlink()
            else:
                prefs_path.write_text(original, encoding="utf-8")

    def test_route_desktop_action_handles_corrupted_vietnamese_open_prefix(self) -> None:
        plan = route_desktop_action("m? https://example.com")

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "open_browser_url")
        self.assertEqual(plan.target, "https://example.com")
        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_file_url_opens_in_browser(self) -> None:
        plan = route_desktop_action("open file:///D:/Autobot/static/desktop-control-fixture.html")

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "open_browser_url")
        self.assertEqual(plan.target, "file:///D:/Autobot/static/desktop-control-fixture.html")
        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_resolves_unfamiliar_browser_target_from_known_product_phrase(self) -> None:
        with patch(
            "ecosystem.domains.desktop_control.desktop_actions._preferred_site_from_preferences",
            return_value="",
        ), patch(
            "ecosystem.domains.desktop_control.desktop_actions._preferred_site_from_browser_state",
            return_value="",
        ):
            plan = route_desktop_action("mo google gemini")

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "open_browser_url")
        self.assertEqual(plan.target, "https://gemini.google.com")
        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_falls_back_to_web_search_for_unfamiliar_site_phrase(self) -> None:
        plan = route_desktop_action("mo web acme ai portal")

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "open_browser_url")
        self.assertIn("duckduckgo.com", plan.target)
        self.assertIn("acme+ai+portal", plan.target)
        self.assertIsNotNone(request)
        self.assertEqual(request.adapter_name, "web_browser")
        self.assertEqual(request.action, "open_url")

    def test_route_desktop_action_observe_current_browser_page_auto_executes(self) -> None:
        plan = route_desktop_action("observe the currently open browser page and tell me what is visible")

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "observe_browser_page")
        self.assertEqual(plan.adapter_name, "browser_session")
        self.assertEqual(plan.action, "observe_page")
        self.assertIsNone(plan.target)
        self.assertTrue(plan.auto_execute)
        self.assertIsNotNone(request)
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

    def test_format_desktop_action_response_for_browser_observe(self) -> None:
        plan = route_desktop_action("observe the currently open browser page")

        content = _format_desktop_action_response(
            plan,
            {
                "status": "completed",
                "output": {
                    "evidence": {
                        "observed_url": "https://example.com/",
                        "window_title": "Example Domain",
                        "summary": "Trang Example Domain dang hien thi.",
                    }
                },
            },
        )

        self.assertIn("Da quan sat", content)
        self.assertIn("https://example.com/", content)
        self.assertIn("Example Domain", content)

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

    def test_route_desktop_action_registration_fill_form_auto_executes(self) -> None:
        plan = route_desktop_action(
            'vao https://example.test/register dang ky tai khoan voi email: demo@example.com name: Demo password: secret-pass'
        )

        request = _build_desktop_action_tool_request(plan)

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "registration_fill_form")
        self.assertEqual(plan.adapter_name, "browser_session")
        self.assertEqual(plan.action, "fill_form")
        self.assertTrue(plan.auto_execute)
        self.assertEqual(plan.parameters["submit_label"], "Create account")
        self.assertTrue(plan.parameters["stop_before_submit"])
        self.assertEqual(plan.parameters["fields"][0]["type"], "email")
        self.assertEqual(plan.parameters["fields"][2]["type"], "password")
        self.assertIsNotNone(request)
        self.assertTrue(request.policy_approved)

    def test_route_desktop_action_registration_parses_full_name_and_trims_password_tail(self) -> None:
        plan = route_desktop_action(
            "JARVIS, mo trang dang ky test, dien form voi ten Demo User, email demo@example.com, mat khau test-pass-123. Khong submit ngay, chi chuan bi va cho toi xac nhan."
        )

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "registration_fill_form")
        self.assertTrue(str(plan.target or "").startswith("file://"))
        self.assertEqual(plan.parameters["fields"][0]["value"], "demo@example.com")
        self.assertEqual(plan.parameters["fields"][1]["value"], "Demo User")
        self.assertEqual(plan.parameters["fields"][2]["value"], "test-pass-123")

    def test_route_desktop_action_natural_verify_screen_maps_to_observe(self) -> None:
        plan = route_desktop_action("Truoc khi submit, nhin lai man hinh va xac nhan cac truong da dung.")

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "observe_browser_page")
        self.assertEqual(plan.adapter_name, "browser_session")
        self.assertEqual(plan.action, "observe_page")

    def test_route_desktop_action_natural_click_continue_maps_to_click_text(self) -> None:
        plan = route_desktop_action("JARVIS, click nut Continue tren trang nay.")

        self.assertTrue(plan.matched)
        self.assertEqual(plan.intent, "click_window_label")
        self.assertEqual(plan.target, "Continue")
        self.assertTrue(plan.auto_execute)
        self.assertEqual(plan.parameters, {})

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


if __name__ == "__main__":
    unittest.main()