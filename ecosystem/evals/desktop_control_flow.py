from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from ecosystem.config import get_settings
from ecosystem.execution import ToolActionManager, ToolActionRequest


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
            self._evaluate_case("ambiguous_target_block", "browser_session.click_text", lambda: self._case_ambiguous_target_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("target_not_visible_block", "browser_session.click_text", lambda: self._case_target_not_visible_block(module_state_dir, module_outputs_dir)),
            self._evaluate_case("desktop_session_detached_block", "browser_session.observe_page", lambda: self._case_desktop_session_detached(module_state_dir, module_outputs_dir)),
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
        browser_session.gui_adapter.execute = self._detached_gui_queue(outputs_dir)  # type: ignore[method-assign]
        browser_session.inspector.describe_screen = lambda **kwargs: {"supported": False, "detail": "vision unavailable"}  # type: ignore[method-assign]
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
