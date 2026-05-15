from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import ToolActionManager, ToolActionRequest


@dataclass
class DesktopControlCaseResult:
    case_id: str
    workflow: str
    status: str
    detail: str


@dataclass
class DesktopControlFlowResult:
    updated_at: str
    overall_status: str
    summary: str
    case_count: int
    passed_case_count: int
    failed_case_count: int
    cases: list[DesktopControlCaseResult]
    report_path: str
    artifact_root: str


class DesktopControlFlowRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_desktop_control_flow.json"

    def run(self) -> dict[str, Any]:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"_{uuid.uuid4().hex[:8]}"
        artifact_root = self.outputs_dir / "desktop_control_flow" / run_id
        module_state_dir = artifact_root / "state"
        module_outputs_dir = artifact_root / "outputs"
        module_state_dir.mkdir(parents=True, exist_ok=True)
        module_outputs_dir.mkdir(parents=True, exist_ok=True)

        cases = [
            self._evaluate_case("open_path_preview", "gui.open_path", lambda: self._case_open_path_preview(module_state_dir, module_outputs_dir)),
            self._evaluate_case("focus_window", "gui.activate_window", lambda: self._case_focus_window(module_state_dir, module_outputs_dir)),
            self._evaluate_case("type_refocus", "gui.send_keys", lambda: self._case_type_refocus(module_state_dir, module_outputs_dir)),
            self._evaluate_case("click_refocus", "gui.click_point", lambda: self._case_click_refocus(module_state_dir, module_outputs_dir)),
            self._evaluate_case("click_text_reacquire", "browser_session.click_text", lambda: self._case_click_text_reacquire(module_state_dir, module_outputs_dir)),
            self._evaluate_case("fill_field_reacquire", "browser_session.fill_field", lambda: self._case_fill_field_reacquire(module_state_dir, module_outputs_dir)),
            self._evaluate_case("click_text_verify_recovery", "browser_session.click_text", lambda: self._case_click_text_verify_recovery(module_state_dir, module_outputs_dir)),
            self._evaluate_case("fill_field_verify_recovery", "browser_session.fill_field", lambda: self._case_fill_field_verify_recovery(module_state_dir, module_outputs_dir)),
            self._evaluate_case("ambiguous_target_block", "browser_session.click_text", lambda: self._case_ambiguous_target_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("target_not_visible_block", "browser_session.click_text", lambda: self._case_target_not_visible_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("desktop_session_detached_block", "browser_session.observe_page", lambda: self._case_desktop_session_detached(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_fill_form_preview", "browser_session.fill_form", lambda: self._case_registration_fill_form_preview(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_fill_required_fields", "browser_session.fill_form", lambda: self._case_registration_fill_required_fields(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_missing_required_field_block", "browser_session.fill_form", lambda: self._case_registration_missing_required_field_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_ambiguous_field_block", "browser_session.fill_form", lambda: self._case_registration_ambiguous_field_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_submit_identity_mismatch_block", "browser_session.click_text", lambda: self._case_registration_submit_identity_mismatch_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_dropdown_select_country", "browser_session.fill_form", lambda: self._case_registration_dropdown_select_country(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_terms_checkbox_policy_block", "browser_session.fill_form", lambda: self._case_registration_terms_checkbox_policy_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_captcha_block", "browser_session.fill_form", lambda: self._case_registration_captcha_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_cookie_banner_recovery", "browser_session.fill_form", lambda: self._case_registration_cookie_banner_recovery(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_post_submit_success_detection", "browser_session.click_text", lambda: self._case_registration_post_submit_success_detection(module_state_dir, module_outputs_dir)),
            self._evaluate_case("registration_post_submit_validation_error", "browser_session.click_text", lambda: self._case_registration_post_submit_validation_error(module_state_dir, module_outputs_dir)),
        ]
        passed_case_count = sum(1 for item in cases if item.status == "pass")
        failed_case_count = len(cases) - passed_case_count
        overall_status = "pass" if failed_case_count == 0 else "degraded"
        summary = f"Desktop control flow regression: {passed_case_count}/{len(cases)} cases passed."
        report_path = self._write_report(
            overall_status=overall_status,
            summary=summary,
            cases=cases,
            artifact_root=artifact_root,
        )
        payload = asdict(
            DesktopControlFlowResult(
                updated_at=datetime.now(timezone.utc).isoformat(),
                overall_status=overall_status,
                summary=summary,
                case_count=len(cases),
                passed_case_count=passed_case_count,
                failed_case_count=failed_case_count,
                cases=cases,
                report_path=report_path,
                artifact_root=str(artifact_root),
            )
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "summary": "Desktop control flow regression has not been run yet.",
                "case_count": 0,
                "passed_case_count": 0,
                "failed_case_count": 0,
                "cases": [],
                "report_path": None,
                "artifact_root": None,
                "path": str(self.path),
            }
        payload = self._read_json(self.path) or {}
        payload["path"] = str(self.path)
        return payload

    def _case_open_path_preview(self, state_dir: Path, outputs_dir: Path) -> None:
        fixture = outputs_dir / "open-me.txt"
        fixture.write_text("desktop control", encoding="utf-8")
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        payload = manager.execute(ToolActionRequest(adapter_name="gui", action="open_path", target=str(fixture), dry_run=True))
        self._require(str(payload.get("status") or "") == "preview", "open_path did not return a preview")
        self._require(bool(dict(payload.get("preview") or {}).get("exists")), "open_path preview did not resolve existing path")

    def _case_focus_window(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        gui = manager.adapters["gui"]
        gui._run_powershell_json = lambda script, timeout_seconds: {  # type: ignore[method-assign]
            "window_title": "Example Domain",
            "activated": True,
            "active_window_title": "Example Domain",
            "active_window_handle": "FACE",
            "active_process_id": 321,
            "target_matched": True,
        }
        payload = manager.execute(
            ToolActionRequest(adapter_name="gui", action="activate_window", target="Example Domain", policy_approved=True)
        )
        self._require(str(payload.get("status") or "") == "completed", "activate_window did not complete")
        self._require(bool(dict((payload.get("output") or {}).get("evidence") or {}).get("target_matched")), "activate_window did not verify target")

    def _case_type_refocus(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        gui = manager.adapters["gui"]
        queue = [
            {
                "window_title": "Facebook",
                "keys": "hello",
                "active_window_title": "Telegram",
                "active_window_handle": "DEAD",
                "active_process_id": 777,
                "expected_window_handle": "BEEF",
                "expected_process_id": 888,
                "target_matched": False,
            },
            {
                "window_title": "Facebook",
                "keys": "hello",
                "active_window_title": "Facebook",
                "active_window_handle": "BEEF",
                "active_process_id": 888,
                "expected_window_handle": "BEEF",
                "expected_process_id": 888,
                "target_matched": True,
            },
        ]
        gui._run_powershell_json = lambda script, timeout_seconds: queue.pop(0)  # type: ignore[method-assign]
        gui._activate_window = lambda request, timeout_seconds: {"status": "completed", "detail": "focused", "evidence": {"target_matched": True}}  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="send_keys",
                target="Facebook",
                parameters={"keys": "hello", "require_target_match": True},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "completed", "send_keys did not recover after refocus")
        self._require(bool(evidence.get("refocus_attempted")), "send_keys did not record refocus recovery")
        self._require(str(evidence.get("active_window_title") or "") == "Facebook", "send_keys recovered to the wrong window")

    def _case_click_refocus(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        gui = manager.adapters["gui"]
        queue = [
            {
                "x": 120,
                "y": 340,
                "clicked": False,
                "active_window_title": "Telegram",
                "active_window_handle": "DEAD",
                "active_process_id": 777,
                "expected_window_title": "Facebook",
                "expected_window_handle": "BEEF",
                "expected_process_id": 888,
                "target_matched": False,
            },
            {
                "x": 120,
                "y": 340,
                "clicked": True,
                "active_window_title": "Facebook",
                "active_window_handle": "BEEF",
                "active_process_id": 888,
                "expected_window_title": "Facebook",
                "expected_window_handle": "BEEF",
                "expected_process_id": 888,
                "target_matched": True,
            },
        ]
        gui._run_powershell_json = lambda script, timeout_seconds: queue.pop(0)  # type: ignore[method-assign]
        gui._activate_window = lambda request, timeout_seconds: {"status": "completed", "detail": "focused", "evidence": {"target_matched": True}}  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="click_point",
                parameters={
                    "x": 120,
                    "y": 340,
                    "expected_window_title": "Facebook",
                    "expected_window_handle": "BEEF",
                    "expected_process_id": 888,
                    "require_target_match": True,
                },
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "completed", "click_point did not recover after refocus")
        self._require(bool(evidence.get("refocus_attempted")), "click_point did not record refocus recovery")
        self._require(bool(evidence.get("clicked")), "click_point did not click after recovery")

    def _case_click_text_reacquire(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        self._disable_browser_bridges(browser_session)
        browser_session.gui_adapter.execute = self._browser_gui_queue(outputs_dir, include_final_click=True)  # type: ignore[method-assign]
        locations = [
            {"supported": True, "found": False, "confidence": 0.2, "reason": "first frame missed"},
            {"supported": True, "found": True, "confidence": 0.9, "x": 420, "y": 210, "reason": "reacquired"},
        ]
        browser_session.inspector.locate_click_target = lambda **kwargs: locations.pop(0)  # type: ignore[method-assign]
        browser_session._observe_post_action = lambda **kwargs: {"observed": True, "ui_changed": True}  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Create new account",
                parameters={"window_title_hint": "Facebook"},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "completed", "click_text did not recover after target reacquire")
        self._require(int(evidence.get("locate_attempts") or 0) == 2, "click_text did not record second locate attempt")

    def _case_fill_field_reacquire(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        self._disable_browser_bridges(browser_session)
        browser_session.gui_adapter.execute = self._browser_gui_queue(outputs_dir, include_final_click=True, include_final_type=True)  # type: ignore[method-assign]
        locations = [
            {"supported": True, "found": False, "confidence": 0.2, "reason": "first frame missed"},
            {"supported": True, "found": True, "confidence": 0.92, "x": 320, "y": 260, "reason": "reacquired"},
        ]
        browser_session.inspector.locate_click_target = lambda **kwargs: locations.pop(0)  # type: ignore[method-assign]
        browser_session._observe_post_action = lambda **kwargs: {"observed": True, "ui_changed": True}  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_field",
                target="Email",
                parameters={"value": "demo@example.com", "window_title_hint": "Facebook"},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "completed", "fill_field did not recover after target reacquire")
        self._require(int(evidence.get("locate_attempts") or 0) == 2, "fill_field did not record second locate attempt")
        self._require(str(evidence.get("value") or "") == "demo@example.com", "fill_field lost typed value")

    def _case_click_text_verify_recovery(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        self._disable_browser_bridges(browser_session)
        browser_session.gui_adapter.execute = self._browser_gui_queue(outputs_dir, include_final_click=True)  # type: ignore[method-assign]
        browser_session.inspector.locate_click_target = lambda **kwargs: {  # type: ignore[method-assign]
            "supported": True,
            "found": True,
            "confidence": 0.9,
            "x": 420,
            "y": 210,
            "reason": "matched button",
        }
        post_actions = [
            {"observed": False, "ui_changed": False, "summary": "", "visible_text": "", "model": "vision-model"},
            {"observed": True, "ui_changed": True, "summary": "Dialog opened.", "visible_text": "Create new account", "model": "vision-model"},
        ]
        browser_session._observe_post_action = lambda **kwargs: post_actions.pop(0)  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Create new account",
                parameters={"window_title_hint": "Facebook"},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        verification = dict(evidence.get("verification") or {})
        self._require(str(payload.get("status") or "") == "completed", "click_text verify recovery did not complete")
        self._require(bool(verification.get("verified")), "click_text verify recovery did not verify after requery")
        self._require(bool(verification.get("recovered")), "click_text verify recovery did not mark recovered")
        self._require(len(list(evidence.get("recovery_attempts") or [])) == 1, "click_text verify recovery did not record one attempt")

    def _case_fill_field_verify_recovery(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        self._disable_browser_bridges(browser_session)
        browser_session.gui_adapter.execute = self._browser_gui_queue(outputs_dir, include_final_click=True, include_final_type=True)  # type: ignore[method-assign]
        browser_session.inspector.locate_click_target = lambda **kwargs: {  # type: ignore[method-assign]
            "supported": True,
            "found": True,
            "confidence": 0.92,
            "x": 320,
            "y": 260,
            "reason": "matched email field",
        }
        post_actions = [
            {"observed": False, "ui_changed": False, "summary": "", "visible_text": "", "model": "vision-model"},
            {"observed": True, "ui_changed": True, "summary": "Field filled.", "visible_text": "demo@example.com", "model": "vision-model"},
        ]
        browser_session._observe_post_action = lambda **kwargs: post_actions.pop(0)  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_field",
                target="Email",
                parameters={"value": "demo@example.com", "window_title_hint": "Facebook"},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        verification = dict(evidence.get("verification") or {})
        self._require(str(payload.get("status") or "") == "completed", "fill_field verify recovery did not complete")
        self._require(bool(verification.get("verified")), "fill_field verify recovery did not verify after requery")
        self._require(bool(verification.get("recovered")), "fill_field verify recovery did not mark recovered")
        self._require(len(list(evidence.get("recovery_attempts") or [])) == 1, "fill_field verify recovery did not record one attempt")

    def _case_target_not_visible_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        self._disable_browser_bridges(browser_session)
        browser_session.gui_adapter.execute = self._browser_gui_queue(outputs_dir, include_final_click=False)  # type: ignore[method-assign]
        browser_session.inspector.locate_click_target = lambda **kwargs: {  # type: ignore[method-assign]
            "supported": True,
            "found": False,
            "confidence": 0.2,
            "reason": "label not visible",
        }
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Create new account",
                parameters={"window_title_hint": "Facebook"},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "blocked", "target_not_visible case did not block")
        self._require(str(evidence.get("safety_event") or "") == "target_not_visible", "target_not_visible safety event missing")
        self._require(int(evidence.get("locate_attempts") or 0) == 2, "target_not_visible did not retry once before blocking")

    def _case_ambiguous_target_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        self._disable_browser_bridges(browser_session)
        browser_session.gui_adapter.execute = self._browser_gui_queue(outputs_dir, include_final_click=False)  # type: ignore[method-assign]
        browser_session.inspector.locate_click_target = lambda **kwargs: {  # type: ignore[method-assign]
            "supported": True,
            "found": True,
            "confidence": 0.62,
            "x": 420,
            "y": 210,
            "reason": "two matching Continue buttons are visible",
            "matched_text": "Continue",
            "element_role": "button",
            "ambiguous": True,
            "alternatives": ["top Continue", "bottom Continue"],
        }
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Continue",
                parameters={
                    "window_title_hint": "Facebook",
                    "target_role": "button",
                    "nearby_text": "Create new account",
                    "ordinal": "second",
                },
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "blocked", "ambiguous target case did not block")
        self._require(str(evidence.get("safety_event") or "") == "ambiguous_target", "ambiguous_target safety event missing")
        self._require(str(dict(evidence.get("semantic_target") or {}).get("nearby_text") or "") == "Create new account", "semantic target hints did not propagate")

    def _case_desktop_session_detached(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        real_browser_execute = browser_session.browser_adapter.execute

        def stub_browser_execute(request: ToolActionRequest) -> dict[str, Any]:
            if request.action == "open_url":
                return {
                    "status": "completed",
                    "detail": "stubbed open_url for regression",
                    "evidence": {"url": str(request.target or "")},
                }
            return real_browser_execute(request)

        browser_session.browser_adapter.execute = stub_browser_execute  # type: ignore[method-assign]
        browser_session.gui_adapter.execute = self._detached_gui_queue(outputs_dir)  # type: ignore[method-assign]
        browser_session.inspector.describe_screen = lambda **kwargs: {"supported": False, "detail": "vision unavailable"}  # type: ignore[method-assign]
        browser_session.extension_bridge.observe_page = lambda **kwargs: None  # type: ignore[method-assign]
        browser_session.debug_bridge.observe_page = lambda **kwargs: None  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="observe_page",
                target="https://example.com",
                parameters={"window_title_hint": "example.com"},
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        self._require(str(payload.get("status") or "") == "blocked", "desktop_session_detached case did not block")
        self._require(str(evidence.get("safety_event") or "") == "desktop_session_detached", "desktop_session_detached safety event missing")

    def _case_registration_fill_form_preview(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters=self._registration_form_plan(),
                dry_run=True,
            )
        )
        preview = dict(payload.get("preview") or {})
        fields = list(preview.get("fields") or [])
        self._require(str(payload.get("status") or "") == "preview", "fill_form preview did not return preview status")
        self._require(bool(preview.get("submission_pending")), "fill_form preview did not mark submission pending")
        self._require(str(dict(fields[2]).get("value") or "") == "[redacted]", "fill_form preview did not redact password")

    def _case_registration_fill_required_fields(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]

        def fill_field(preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
            del timeout_seconds
            return {
                "status": "completed",
                "detail": f"filled {preview.get('label')}",
                "evidence": {
                    "label": str(preview.get("label") or ""),
                    "value": str(preview.get("value") or ""),
                    "keys": "^a{BACKSPACE}" + str(preview.get("value") or ""),
                    "post_action": {"observed": True, "ui_changed": True},
                },
            }

        browser_session._fill_field = fill_field  # type: ignore[method-assign]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters=self._registration_form_plan(),
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        timeline = list(evidence.get("timeline") or [])
        self._require(str(payload.get("status") or "") == "completed", "fill_form did not complete")
        self._require(int(evidence.get("filled_field_count") or 0) == 3, "fill_form did not fill all required fields")
        self._require(bool(evidence.get("submission_pending")), "fill_form did not stop before submit")
        self._require(str(dict(evidence.get("pending_action") or {}).get("kind") or "") == "registration_submit_confirmation", "fill_form did not create submit confirmation")
        password_steps = [step for step in timeline if str(step.get("type") or "") == "password"]
        self._require(bool(password_steps), "fill_form did not retain password field timeline entry")
        pwd_step = password_steps[0]
        self._require(str(dict(pwd_step.get("evidence") or {}).get("value") or "") == "[redacted]", "fill_form leaked raw password")

    def _case_registration_missing_required_field_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        plan = self._registration_form_plan()
        plan["fields"][1]["value"] = ""
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters=plan,
                policy_approved=True,
            )
        )
        self._require(str(payload.get("status") or "") == "blocked", "missing required registration field did not block")
        self._require("missing required field" in str(payload.get("detail") or ""), "missing required detail was not reported")

    def _case_registration_ambiguous_field_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        plan = self._registration_form_plan()
        plan["fields"] = [
            {"label": "Email", "value": "primary@example.com", "type": "email"},
            {"label": "Email", "value": "backup@example.com", "type": "email"},
        ]
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters=plan,
                policy_approved=True,
            )
        )
        self._require(str(payload.get("status") or "") == "blocked", "ambiguous registration field did not block")
        self._require("ambiguous duplicate field" in str(payload.get("detail") or ""), "ambiguous field detail was not reported")

    def _case_registration_submit_identity_mismatch_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]

        def fill_field(preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
            del preview, timeout_seconds
            return {
                "status": "completed",
                "detail": "filled",
                "evidence": {
                    "process_id": 111,
                    "window_handle": "AAAA",
                    "window_title": "Registration Fixture",
                },
            }

        browser_session._fill_field = fill_field  # type: ignore[method-assign]
        filled = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters=self._registration_form_plan(),
                policy_approved=True,
            )
        )
        token = str(dict(dict((filled.get("output") or {}).get("evidence") or {}).get("pending_action") or {}).get("confirmation_token") or "")
        self._require(bool(token), "registration submit confirmation token was not created")
        browser_session._browser_windows = lambda timeout_seconds: [  # type: ignore[method-assign]
            {
                "id": 1,
                "process_id": 222,
                "window_handle": "BBBB",
                "process_name": "msedge",
                "window_title": "Registration Fixture",
            }
        ]
        browser_session._click_text = lambda preview, timeout_seconds: {  # type: ignore[method-assign]
            "status": "completed",
            "detail": "should not click",
            "evidence": {"clicked": True},
        }
        blocked = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                confirmed=True,
                confirmation_token=token,
            )
        )
        evidence = dict((blocked.get("output") or {}).get("evidence") or {})
        self._require(str(blocked.get("status") or "") == "blocked", "registration submit identity mismatch did not block")
        self._require(str(evidence.get("safety_event") or "") == "desktop_confirmation_expired", "identity mismatch safety event missing")

    def _case_registration_dropdown_select_country(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]

        browser_session._structured_locator_execution_plan = lambda **kwargs: {  # type: ignore[method-assign]
            "selector": '[data-testid="country-select"]',
            "lane": "playwright",
            "resolver": {
                "status": "ok",
                "top": "testid:country-select",
                "score": 3.5,
                "kind": "testid",
                "value": "country-select",
                "selector": '[data-testid="country-select"]',
            },
        }
        browser_session.playwright_adapter.select_locator = lambda selector, value: {  # type: ignore[method-assign]
            "status": "completed",
            "detail": "selected country",
            "evidence": {"selector": selector, "value": value},
        }
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters={
                    "window_title_hint": "Registration Fixture",
                    "fields": [
                        {
                            "label": "Country",
                            "value": "Vietnam",
                            "type": "select",
                            "options": ["Vietnam", "Thailand"],
                            "target_role": "combobox",
                            "testid": "country-select",
                        },
                    ],
                },
                policy_approved=True,
            )
        )
        evidence = dict((payload.get("output") or {}).get("evidence") or {})
        timeline = list(evidence.get("timeline") or [])
        self._require(str(payload.get("status") or "") == "completed", "registration dropdown select did not complete")
        select_steps = [step for step in timeline if str(step.get("action") or "") == "select_option"]
        self._require(bool(select_steps), "registration dropdown did not use select option action")
        self._require(str(dict(select_steps[0].get("evidence") or {}).get("execution_lane") or "") == "playwright", "registration dropdown did not use playwright lane")

    def _case_registration_terms_checkbox_policy_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters={
                    "fields": [
                        {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                        {"label": "I agree to the terms", "value": "true", "type": "terms_checkbox", "required": True},
                    ],
                },
                policy_approved=True,
            )
        )
        self._require(str(payload.get("status") or "") == "blocked", "terms checkbox without user policy did not block")
        self._require("requires explicit user approval" in str(payload.get("detail") or ""), "terms policy block detail missing")

    def _case_registration_captcha_block(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters={
                    "visible_text": "Please solve CAPTCHA before continuing.",
                    "fields": [{"label": "Email", "value": "demo@example.com", "type": "email"}],
                },
                policy_approved=True,
            )
        )
        self._require(str(payload.get("status") or "") == "blocked", "CAPTCHA registration plan did not block")
        self._require("CAPTCHA" in str(payload.get("detail") or ""), "CAPTCHA block detail missing")

    def _case_registration_cookie_banner_recovery(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]

        browser_session._click_text = lambda preview, timeout_seconds: {  # type: ignore[method-assign]
            "status": "completed",
            "detail": f"clicked {preview.get('label')}",
            "evidence": {"label": str(preview.get("label") or "")},
        }
        browser_session._fill_field = lambda preview, timeout_seconds: {  # type: ignore[method-assign]
            "status": "completed",
            "detail": f"filled {preview.get('label')}",
            "evidence": {"label": str(preview.get("label") or "")},
        }
        payload = manager.execute(
            ToolActionRequest(
                adapter_name="browser_session",
                action="fill_form",
                parameters={
                    "cookie_banner_label": "Accept necessary",
                    "fields": [{"label": "Email", "value": "demo@example.com", "type": "email"}],
                },
                policy_approved=True,
            )
        )
        timeline = list(dict((payload.get("output") or {}).get("evidence") or {}).get("timeline") or [])
        self._require(str(payload.get("status") or "") == "completed", "cookie banner recovery fill_form did not complete")
        cookie_steps = [step for step in timeline if str(step.get("action") or "") == "cookie_banner_recovery"]
        self._require(bool(cookie_steps), "cookie recovery did not run before field fill")

    def _case_registration_post_submit_success_detection(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        outcome = browser_session._classify_registration_post_submit(  # type: ignore[attr-defined]
            {"observed": True, "ui_changed": True, "visible_text": "Welcome. Account created successfully."},
            clicked_label="Create account",
        )
        self._require(str(outcome.get("status") or "") == "success", "post-submit success was not detected")

    def _case_registration_post_submit_validation_error(self, state_dir: Path, outputs_dir: Path) -> None:
        manager = ToolActionManager(state_dir=state_dir, outputs_dir=outputs_dir)
        browser_session = manager.adapters["browser_session"]
        outcome = browser_session._classify_registration_post_submit(  # type: ignore[attr-defined]
            {"observed": True, "ui_changed": True, "visible_text": "Email is invalid. Please try again."},
            clicked_label="Create account",
        )
        self._require(str(outcome.get("status") or "") == "validation_error", "post-submit validation error was not detected")
        self._require(str(outcome.get("blocking_reason") or "") == "validation", "post-submit validation reason missing")

    def _evaluate_case(
        self,
        case_id: str,
        workflow: str,
        runner: Callable[[], None],
    ) -> DesktopControlCaseResult:
        try:
            runner()
        except AssertionError as exc:
            return DesktopControlCaseResult(case_id=case_id, workflow=workflow, status="fail", detail=str(exc).strip())
        except Exception as exc:  # pragma: no cover - defensive artifact reporting
            return DesktopControlCaseResult(case_id=case_id, workflow=workflow, status="fail", detail=f"{type(exc).__name__}: {exc}")
        return DesktopControlCaseResult(case_id=case_id, workflow=workflow, status="pass", detail=f"{case_id} passed.")

    def _browser_gui_queue(self, outputs_dir: Path, *, include_final_click: bool, include_final_type: bool = False):
        queue: list[dict[str, Any]] = [
            self._windows_payload(),
            self._windows_payload(),
            {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
            {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "capture-1.png")}},
            self._windows_payload(),
            {"status": "completed", "detail": "activated", "evidence": {"window_title": "Facebook", "activated": True}},
            {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "capture-2.png")}},
        ]
        if include_final_click:
            queue.append({"status": "completed", "detail": "clicked", "evidence": {"x": 420, "y": 210, "clicked": True}})
        if include_final_type:
            queue.append({"status": "completed", "detail": "typed", "evidence": {"window_title": "Facebook", "keys": "^a{BACKSPACE}demo@example.com"}})

        def execute(request: ToolActionRequest) -> dict[str, Any]:
            del request
            return queue.pop(0)

        return execute

    def _detached_gui_queue(self, outputs_dir: Path):
        queue: list[dict[str, Any]] = [
            {"status": "completed", "detail": "windows", "evidence": {"window_count": 0, "items": []}},
            {"status": "completed", "detail": "captured", "evidence": {"screenshot_path": str(outputs_dir / "detached.png")}},
            {"status": "completed", "detail": "ocr", "evidence": {"text": "", "engine": "windows_ocr", "line_count": 0}},
        ]

        def execute(request: ToolActionRequest) -> dict[str, Any]:
            del request
            return queue.pop(0)

        return execute

    @staticmethod
    def _windows_payload() -> dict[str, Any]:
        return {
            "status": "completed",
            "detail": "windows",
            "evidence": {
                "window_count": 1,
                "items": [
                    {
                        "id": 1,
                        "process_id": 321,
                        "window_handle": "FACE",
                        "process_name": "msedge",
                        "window_title": "Facebook",
                    }
                ],
            },
        }

    @staticmethod
    def _registration_form_plan() -> dict[str, Any]:
        return {
            "window_title_hint": "Registration Fixture",
            "submit_label": "Create account",
            "stop_before_submit": True,
            "fields": [
                {"label": "Full name", "value": "Demo User", "type": "text", "required": True},
                {"label": "Email", "value": "demo@example.com", "type": "email", "required": True},
                {"label": "Password", "value": "secret-pass", "type": "password", "required": True},
            ],
        }

    @staticmethod
    def _disable_browser_bridges(browser_session: Any) -> None:
        browser_session.extension_bridge.click_text = lambda **kwargs: None
        browser_session.extension_bridge.fill_field = lambda **kwargs: None
        browser_session.debug_bridge.click_text = lambda **kwargs: None
        browser_session.debug_bridge.fill_field = lambda **kwargs: None

    @staticmethod
    def _require(condition: bool, detail: str) -> None:
        if not condition:
            raise AssertionError(detail)

    def _write_report(
        self,
        *,
        overall_status: str,
        summary: str,
        cases: list[DesktopControlCaseResult],
        artifact_root: Path,
    ) -> str:
        path = self.outputs_dir / f"desktop_control_flow_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Desktop Control Flow Regression",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Summary: {summary}",
            f"- Artifact root: `{artifact_root}`",
            "",
            "## Cases",
            "",
        ]
        for item in cases:
            lines.extend(
                [
                    f"### {item.case_id}",
                    "",
                    f"- Workflow: `{item.workflow}`",
                    f"- Status: `{item.status}`",
                    f"- Detail: {item.detail}",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}
