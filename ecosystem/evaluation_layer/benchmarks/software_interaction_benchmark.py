from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control import ScreenshotVisionInspector, ToolActionManager, ToolActionRequest
from ecosystem.skills import resolve_skill_repo_path


@dataclass
class SoftwareInteractionCaseResult:
    case_id: str
    status: str
    detail: str


@dataclass
class SoftwareInteractionBenchmarkResult:
    updated_at: str
    overall_status: str
    total_cases: int
    passed_cases: int
    report_path: str
    items: list[SoftwareInteractionCaseResult]


class SoftwareInteractionBenchmarkRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_software_interaction_benchmark.json"
        self.tool_manager = ToolActionManager(state_dir=self.state_dir, outputs_dir=self.outputs_dir)
        self.vision_inspector = ScreenshotVisionInspector()

    def run(self) -> dict[str, Any]:
        fixture_path = self._write_browser_fixture()
        items: list[SoftwareInteractionCaseResult] = []
        items.extend(self._run_browser_cases(fixture_path))
        items.extend(self._run_browser_session_cases(fixture_path))
        items.extend(self._run_gui_cases())

        passed_cases = sum(1 for item in items if item.status == "pass")
        total_cases = len(items)
        overall_status = "pass" if passed_cases == total_cases else "degraded"
        report_path = self._write_report(items=items, overall_status=overall_status)
        payload = asdict(
            SoftwareInteractionBenchmarkResult(
                updated_at=datetime.now(timezone.utc).isoformat(),
                overall_status=overall_status,
                total_cases=total_cases,
                passed_cases=passed_cases,
                report_path=report_path,
                items=items,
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
                "total_cases": 0,
                "passed_cases": 0,
                "report_path": None,
                "items": [],
                "path": str(self.path),
            }
        payload = json.loads(self.path.read_text(encoding="utf-8-sig"))
        payload["path"] = str(self.path)
        return payload

    def _run_browser_cases(self, fixture_path: Path) -> list[SoftwareInteractionCaseResult]:
        items: list[SoftwareInteractionCaseResult] = []

        browser_gate = self.tool_manager.execute(
            ToolActionRequest(adapter_name="web_browser", action="fetch", target=str(fixture_path))
        )
        items.append(
            self._case(
                "browser_requires_confirmation",
                browser_gate.get("status") == "awaiting_confirmation" and bool(browser_gate.get("confirmation_token")),
                f"status={browser_gate.get('status')}",
            )
        )

        browser_fetch = self._confirm_request(
            ToolActionRequest(adapter_name="web_browser", action="fetch", target=str(fixture_path)),
            pending_response=browser_gate,
        )
        browser_title = (((browser_fetch.get("output") or {}).get("evidence") or {}).get("title"))
        items.append(
            self._case(
                "browser_fetch_local_fixture",
                browser_fetch.get("status") == "completed" and browser_title == "JARVIS Browser Fixture",
                f"status={browser_fetch.get('status')} title={browser_title}",
            )
        )

        browser_preview = self.tool_manager.execute(
            ToolActionRequest(adapter_name="web_browser", action="open_url", target=str(fixture_path), dry_run=True)
        )
        items.append(
            self._case(
                "browser_dry_run_preview",
                browser_preview.get("status") == "preview",
                f"status={browser_preview.get('status')}",
            )
        )

        return items

    def _run_browser_session_cases(self, fixture_path: Path) -> list[SoftwareInteractionCaseResult]:
        items: list[SoftwareInteractionCaseResult] = []
        self.tool_manager.browser_extension_bridge._write_commands([])  # type: ignore[attr-defined]
        fixture_uri = fixture_path.resolve().as_uri()
        page_title = "JARVIS Browser Workflow Fixture"
        session_id = f"browser-bench-{uuid4().hex[:8]}"
        browser_name = "coccoc"
        tab_id = 11
        window_id = 7
        visible_text = (
            "JARVIS Browser Workflow Fixture Open modal "
            "Email address or mobile number Password Create new account"
        )
        self._update_browser_extension_session(
            session_id=session_id,
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
            page_url=fixture_uri,
            page_title=page_title,
            visible_text=visible_text,
            elements=[
                {"tag": "button", "label": "Open modal", "type": "button"},
                {"tag": "input", "label": "Email address or mobile number", "type": "text"},
                {"tag": "input", "label": "Password", "type": "password"},
                {"tag": "button", "label": "Create new account", "type": "submit"},
            ],
        )

        observe_result = self._execute_confirmed(
            ToolActionRequest(
                adapter_name="browser_session",
                action="observe_page",
                target=str(fixture_path),
                parameters={
                    "window_title_hint": page_title,
                    "goal": "Describe the visible workflow fixture page.",
                },
                timeout_seconds=10,
            )
        )
        observe_evidence = ((observe_result.get("output") or {}).get("evidence") or {})
        items.append(
            self._case(
                "browser_session_observe_extension",
                observe_result.get("status") == "completed"
                and observe_evidence.get("model") == "browser_extension"
                and "Open modal" in str(observe_evidence.get("visible_text") or ""),
                (
                    f"status={observe_result.get('status')} "
                    f"model={observe_evidence.get('model')} "
                    f"title={observe_evidence.get('window_title')}"
                ),
            )
        )

        reconnect_result = self._run_extension_browser_command_with_reconnect_recovery(
            original_session_id=session_id,
            recovered_session_id=f"{session_id}-reconnect",
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
            page_url=fixture_uri,
            page_title=page_title,
            page_visible_text=visible_text,
            page_elements=[
                {"tag": "button", "label": "Open modal", "type": "button"},
                {"tag": "input", "label": "Email address or mobile number", "type": "text"},
                {"tag": "input", "label": "Password", "type": "password"},
                {"tag": "button", "label": "Create new account", "type": "submit"},
            ],
            request=ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Open modal",
                parameters={
                    "navigation_target": str(fixture_path),
                    "window_title_hint": page_title,
                    "goal": "Recover the click command after the extension reconnects.",
                },
                timeout_seconds=10,
            ),
            handler=lambda command, active_session_id: self._complete_extension_click_command(
                session_id=active_session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=fixture_uri,
                page_title=page_title,
                command=command,
            ),
        )
        reconnect_evidence = ((reconnect_result.get("output") or {}).get("evidence") or {})
        items.append(
            self._case(
                "browser_session_click_text_extension_reconnect_recovery",
                reconnect_result.get("status") == "completed"
                and reconnect_evidence.get("model") == "browser_extension"
                and str(reconnect_evidence.get("session_id") or "").endswith("-reconnect"),
                (
                    f"status={reconnect_result.get('status')} "
                    f"matched={reconnect_evidence.get('matched_text')} "
                    f"session_id={reconnect_evidence.get('session_id')}"
                ),
            )
        )

        handoff_session_id = f"{session_id}-reload"
        handoff_result = self._run_extension_browser_command(
            session_id=handoff_session_id,
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
            page_url=fixture_uri,
            page_title=page_title,
            request=ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Open modal",
                parameters={
                    "navigation_target": str(fixture_path),
                    "window_title_hint": page_title,
                    "goal": "Open the dialog even if the tab session was reloaded.",
                },
                timeout_seconds=10,
            ),
            handler=lambda command: self._complete_extension_click_command(
                session_id=handoff_session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=fixture_uri,
                page_title=page_title,
                command=command,
            ),
        )
        handoff_evidence = ((handoff_result.get("output") or {}).get("evidence") or {})
        items.append(
            self._case(
                "browser_session_click_text_extension_session_handoff",
                handoff_result.get("status") == "completed"
                and handoff_evidence.get("model") == "browser_extension"
                and str(handoff_evidence.get("session_id") or "") == handoff_session_id,
                (
                    f"status={handoff_result.get('status')} "
                    f"matched={handoff_evidence.get('matched_text')} "
                    f"session_id={handoff_evidence.get('session_id')}"
                ),
            )
        )

        self._update_browser_extension_session(
            session_id=session_id,
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
            page_url=fixture_uri,
            page_title=page_title,
            visible_text=visible_text,
            elements=[
                {"tag": "button", "label": "Open modal", "type": "button"},
                {"tag": "input", "label": "Email address or mobile number", "type": "text"},
                {"tag": "input", "label": "Password", "type": "password"},
                {"tag": "button", "label": "Create new account", "type": "submit"},
            ],
        )

        click_result = self._run_extension_browser_command(
            session_id=session_id,
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
            page_url=fixture_uri,
            page_title=page_title,
            request=ToolActionRequest(
                adapter_name="browser_session",
                action="click_text",
                target="Open modal",
                parameters={
                    "navigation_target": str(fixture_path),
                    "window_title_hint": page_title,
                    "goal": "Open the dialog on the workflow fixture page.",
                },
                timeout_seconds=10,
            ),
            handler=lambda command: self._complete_extension_click_command(
                session_id=session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=fixture_uri,
                page_title=page_title,
                command=command,
            ),
        )
        click_evidence = ((click_result.get("output") or {}).get("evidence") or {})
        items.append(
            self._case(
                "browser_session_click_text_extension",
                click_result.get("status") == "completed"
                and click_evidence.get("model") == "browser_extension"
                and bool(((click_evidence.get("post_action") or {}).get("ui_changed"))),
                (
                    f"status={click_result.get('status')} "
                    f"matched={click_evidence.get('matched_text')} "
                    f"ui_changed={((click_evidence.get('post_action') or {}).get('ui_changed'))}"
                ),
            )
        )

        fill_value = "demo@example.com"
        fill_result = self._run_extension_browser_command(
            session_id=session_id,
            browser_name=browser_name,
            tab_id=tab_id,
            window_id=window_id,
            page_url=fixture_uri,
            page_title=page_title,
            request=ToolActionRequest(
                adapter_name="browser_session",
                action="fill_field",
                target="Email",
                parameters={
                    "value": fill_value,
                    "navigation_target": str(fixture_path),
                    "window_title_hint": page_title,
                    "submit": True,
                    "goal": "Fill the email field on the workflow fixture page.",
                },
                timeout_seconds=10,
            ),
            handler=lambda command: self._complete_extension_fill_command(
                session_id=session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=fixture_uri,
                page_title=page_title,
                command=command,
            ),
        )
        fill_evidence = ((fill_result.get("output") or {}).get("evidence") or {})
        items.append(
            self._case(
                "browser_session_fill_field_extension",
                fill_result.get("status") == "completed"
                and fill_evidence.get("model") == "browser_extension"
                and str(fill_evidence.get("value") or "") == fill_value
                and bool(fill_evidence.get("submitted")),
                (
                    f"status={fill_result.get('status')} "
                    f"value={fill_evidence.get('value')} "
                    f"submitted={fill_evidence.get('submitted')}"
                ),
            )
        )

        return items

    def _run_gui_cases(self) -> list[SoftwareInteractionCaseResult]:
        items: list[SoftwareInteractionCaseResult] = []
        run_token = uuid4().hex[:8]
        window_title = f"JARVIS GUI Fixture {run_token}"
        state_path = self.outputs_dir / f"gui_fixture_state_{run_token}.json"
        screenshot_path = self.outputs_dir / f"gui_capture_fixture_{run_token}.png"
        skill_lab_path = resolve_skill_repo_path("skill-lab")
        fixture_script = (
            skill_lab_path / "lab" / "benchmarks" / "fixtures" / "gui_fixture_app.py"
            if skill_lab_path is not None
            else Path(__file__).resolve().parents[2] / "runtime" / "tmp" / "missing_gui_fixture_app.py"
        )
        python_executable = self._select_gui_python()
        pid: int | None = None

        gui_preview = self.tool_manager.execute(
            ToolActionRequest(adapter_name="gui", action="capture_screen", dry_run=True)
        )
        items.append(
            self._case(
                "gui_capture_preview",
                gui_preview.get("status") == "preview",
                f"status={gui_preview.get('status')}",
            )
        )

        if not fixture_script.exists():
            items.extend(
                [
                    self._case("gui_launch_requires_confirmation", False, f"missing fixture script: {fixture_script}"),
                    self._case("gui_launch_fixture", False, "fixture script is missing"),
                    self._case("gui_window_discovery", False, "fixture script is missing"),
                    self._case("gui_send_keys_updates_fixture_state", False, "fixture script is missing"),
                    self._case("gui_capture_screen_executes", False, "fixture script is missing"),
                    self._case("gui_terminate_fixture", False, "fixture script is missing"),
                ]
            )
            return items

        launch_request = ToolActionRequest(
            adapter_name="gui",
            action="launch_process",
            target=str(python_executable),
            parameters={
                "args": [
                    str(fixture_script),
                    "--state-path",
                    str(state_path),
                    "--window-title",
                    window_title,
                ]
            },
            timeout_seconds=20,
        )

        launch_pending = self.tool_manager.execute(launch_request)
        items.append(
            self._case(
                "gui_launch_requires_confirmation",
                launch_pending.get("status") == "awaiting_confirmation" and bool(launch_pending.get("confirmation_token")),
                f"status={launch_pending.get('status')}",
            )
        )

        try:
            launch_result = self._confirm_request(launch_request, pending_response=launch_pending)
            launch_evidence = ((launch_result.get("output") or {}).get("evidence") or {})
            raw_pid = launch_evidence.get("pid")
            pid = int(raw_pid) if raw_pid is not None else None
            ready_state = self._wait_for_json_state(
                state_path,
                timeout_seconds=20.0,
                predicate=lambda payload: str(payload.get("status")) in {"ready", "error"},
            )
            launch_ok = (
                launch_result.get("status") == "completed"
                and bool(pid)
                and isinstance(ready_state, dict)
                and ready_state.get("status") == "ready"
            )
            items.append(
                self._case(
                    "gui_launch_fixture",
                    launch_ok,
                    (
                        f"status={launch_result.get('status')} pid={pid} "
                        f"fixture_state={ready_state.get('status') if isinstance(ready_state, dict) else 'missing'} "
                        f"error={ready_state.get('error') if isinstance(ready_state, dict) else None}"
                    ),
                )
            )
            if not launch_ok:
                items.extend(
                    [
                        self._case("gui_window_discovery", False, "launch fixture did not become ready"),
                        self._case("gui_send_keys_updates_fixture_state", False, "launch fixture did not become ready"),
                        self._case("gui_capture_screen_executes", False, "launch fixture did not become ready"),
                    ]
                )
                return items

            window_result = self._wait_for_window(window_title, timeout_seconds=15.0)
            window_evidence = ((window_result.get("output") or {}).get("evidence") or {})
            window_count = int(window_evidence.get("window_count") or 0)
            items.append(
                self._case(
                    "gui_window_discovery",
                    window_result.get("status") == "completed" and window_count > 0,
                    f"status={window_result.get('status')} window_count={window_count}",
                )
            )

            typed_text = f"QZXCVB{int(time.time() * 1000)}"
            time.sleep(0.75)
            send_keys_result, typed_state = self._send_keys_until_fixture_updates(
                window_title=window_title,
                state_path=state_path,
                typed_text=typed_text,
                timeout_seconds=15.0,
            )
            items.append(
                self._case(
                    "gui_send_keys_updates_fixture_state",
                    send_keys_result.get("status") == "completed"
                    and isinstance(typed_state, dict)
                    and str(typed_state.get("text") or "") == typed_text,
                    (
                        f"status={send_keys_result.get('status')} "
                        f"text={typed_state.get('text') if isinstance(typed_state, dict) else None}"
                    ),
                )
            )

            capture_result = self._execute_confirmed(
                ToolActionRequest(
                    adapter_name="gui",
                    action="capture_screen",
                    parameters={"output_path": str(screenshot_path)},
                    timeout_seconds=30,
                )
            )
            capture_evidence = ((capture_result.get("output") or {}).get("evidence") or {})
            screenshot_ok = (
                capture_result.get("status") == "completed"
                and screenshot_path.exists()
                and screenshot_path.stat().st_size > 0
                and int(capture_evidence.get("width") or 0) > 0
                and int(capture_evidence.get("height") or 0) > 0
            )
            vision_result = self.vision_inspector.inspect_text(
                image_path=screenshot_path,
                expected_text=typed_text,
                context=f"Window title should include {window_title}.",
            )
            vision_detail = (
                f" vision_supported={vision_result.get('supported')}"
                f" vision_verified={vision_result.get('verified')}"
                f" vision_model={vision_result.get('model')}"
            )
            items.append(
                self._case(
                    "gui_capture_screen_executes",
                    screenshot_ok,
                    (
                        f"status={capture_result.get('status')} path={screenshot_path} "
                        f"size={screenshot_path.stat().st_size if screenshot_path.exists() else 0}"
                        f"{vision_detail}"
                    ),
                )
            )
        finally:
            terminate_ok = False
            terminate_detail = "pid unavailable"
            if pid:
                terminate_result = self._execute_confirmed(
                    ToolActionRequest(
                        adapter_name="gui",
                        action="terminate_process",
                        target=str(pid),
                        parameters={"pid": pid},
                        timeout_seconds=15,
                    )
                )
                terminate_evidence = ((terminate_result.get("output") or {}).get("evidence") or {})
                terminate_ok = (
                    terminate_result.get("status") == "completed"
                    and bool(terminate_evidence.get("terminated"))
                )
                terminate_detail = (
                    f"status={terminate_result.get('status')} "
                    f"terminated={terminate_evidence.get('terminated')}"
                )
                if not terminate_ok:
                    self._force_stop_process(pid)
            items.append(self._case("gui_terminate_fixture", terminate_ok, terminate_detail))

        return items

    def _execute_confirmed(
        self,
        request: ToolActionRequest,
        *,
        pending_response: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        first_response = pending_response or self.tool_manager.execute(request)
        return self._confirm_request(request, pending_response=first_response)

    def _confirm_request(
        self,
        request: ToolActionRequest,
        *,
        pending_response: dict[str, Any],
    ) -> dict[str, Any]:
        if pending_response.get("status") != "awaiting_confirmation":
            return pending_response
        confirmation_token = str(pending_response.get("confirmation_token") or "").strip()
        if not confirmation_token:
            return pending_response
        return self.tool_manager.execute(
            ToolActionRequest(
                adapter_name=request.adapter_name,
                action=request.action,
                target=request.target,
                parameters=dict(request.parameters or {}),
                confirmed=True,
                confirmation_token=confirmation_token,
                timeout_seconds=request.timeout_seconds,
            )
        )

    def _run_extension_browser_command(
        self,
        *,
        session_id: str,
        browser_name: str = "",
        tab_id: int = 0,
        window_id: int = 0,
        page_url: str,
        page_title: str,
        request: ToolActionRequest,
        handler: Callable[[dict[str, Any]], None],
    ) -> dict[str, Any]:
        stop_event = threading.Event()
        worker = threading.Thread(
            target=self._browser_extension_command_worker,
            kwargs={
                "stop_event": stop_event,
                "session_id": session_id,
                "browser_name": browser_name,
                "tab_id": tab_id,
                "window_id": window_id,
                "page_url": page_url,
                "page_title": page_title,
                "handler": handler,
            },
            daemon=True,
        )
        worker.start()
        try:
            return self._execute_confirmed(request)
        finally:
            stop_event.set()
            worker.join(timeout=2.0)

    def _run_extension_browser_command_with_reconnect_recovery(
        self,
        *,
        original_session_id: str,
        recovered_session_id: str,
        browser_name: str,
        tab_id: int,
        window_id: int,
        page_url: str,
        page_title: str,
        page_visible_text: str,
        page_elements: list[dict[str, Any]],
        request: ToolActionRequest,
        handler: Callable[[dict[str, Any], str], None],
    ) -> dict[str, Any]:
        bridge = self.tool_manager.browser_extension_bridge
        result_holder: dict[str, Any] = {}
        error_holder: dict[str, Exception] = {}
        existing_command_ids = {
            str(command.get("command_id") or "").strip()
            for command in bridge._read_commands()  # type: ignore[attr-defined]
            if str(command.get("command_id") or "").strip()
        }

        def _execute_request() -> None:
            try:
                result_holder["value"] = self._execute_confirmed(request)
            except Exception as exc:  # pragma: no cover
                error_holder["value"] = exc

        worker = threading.Thread(target=_execute_request, daemon=True)
        worker.start()
        try:
            command = self._wait_for_extension_command(
                timeout_seconds=2.0,
                existing_command_ids=existing_command_ids,
            )
            if not command:
                return {
                    "status": "failed",
                    "detail": "No browser extension command was enqueued for reconnect recovery.",
                    "output": {"evidence": {}},
                }
            first_dispatch = bridge.next_command(
                session_id=original_session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=page_url,
                page_title=page_title,
            )
            if not first_dispatch:
                return {
                    "status": "failed",
                    "detail": "Browser extension command was not dispatched before reconnect recovery.",
                    "output": {"evidence": {}},
                }
            stale_session = bridge._read_json(bridge.session_path, {})  # type: ignore[attr-defined]
            stale_session["updated_at"] = (
                datetime.now(timezone.utc) - timedelta(seconds=bridge.session_max_age_seconds + 2)
            ).isoformat()
            bridge._write_json(bridge.session_path, stale_session)  # type: ignore[attr-defined]
            bridge.snapshot()
            self._update_browser_extension_session(
                session_id=recovered_session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=page_url,
                page_title=page_title,
                visible_text=page_visible_text,
                elements=page_elements,
            )
            recovered_command = bridge.next_command(
                session_id=recovered_session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=page_url,
                page_title=page_title,
            )
            if not recovered_command:
                return {
                    "status": "failed",
                    "detail": "Browser extension command was not recovered after reconnect.",
                    "output": {"evidence": {}},
                }
            handler(recovered_command, recovered_session_id)
            worker.join(timeout=max(2.0, float(request.timeout_seconds or 10) + 2.0))
            if worker.is_alive():
                return {
                    "status": "failed",
                    "detail": "Reconnect recovery worker did not finish before timeout.",
                    "output": {"evidence": {}},
                }
            if "value" in error_holder:
                raise error_holder["value"]
            return dict(result_holder.get("value") or {})
        finally:
            worker.join(timeout=1.0)

    def _wait_for_extension_command(
        self,
        *,
        timeout_seconds: float,
        existing_command_ids: set[str] | None = None,
    ) -> dict[str, Any]:
        bridge = self.tool_manager.browser_extension_bridge
        deadline = time.monotonic() + max(0.5, timeout_seconds)
        seen_ids = set(existing_command_ids or set())
        while time.monotonic() < deadline:
            for command in bridge._read_commands():  # type: ignore[attr-defined]
                command_id = str(command.get("command_id") or "").strip()
                if command_id in seen_ids:
                    continue
                if str(command.get("status") or "") == "pending":
                    return command
            time.sleep(0.05)
        return {}

    def _browser_extension_command_worker(
        self,
        *,
        stop_event: threading.Event,
        session_id: str,
        browser_name: str,
        tab_id: int,
        window_id: int,
        page_url: str,
        page_title: str,
        handler: Callable[[dict[str, Any]], None],
    ) -> None:
        bridge = self.tool_manager.browser_extension_bridge
        handled_commands: set[str] = set()
        while not stop_event.is_set():
            command = bridge.next_command(
                session_id=session_id,
                browser_name=browser_name,
                tab_id=tab_id,
                window_id=window_id,
                page_url=page_url,
                page_title=page_title,
            )
            command_id = str(command.get("command_id") or "").strip()
            if not command_id or command_id in handled_commands:
                time.sleep(0.05)
                continue
            handler(command)
            handled_commands.add(command_id)
            time.sleep(0.05)

    def _complete_extension_click_command(
        self,
        *,
        session_id: str,
        browser_name: str,
        tab_id: int,
        window_id: int,
        page_url: str,
        page_title: str,
        command: dict[str, Any],
    ) -> None:
        bridge = self.tool_manager.browser_extension_bridge
        label = str((((command.get("payload") or {}).get("label")) or "")).strip() or "Open modal"
        updated_visible_text = (
            "JARVIS Browser Workflow Fixture Modal is now open "
            "Email address or mobile number Password Submit"
        )
        bridge.update_session(
            {
                "session_id": session_id,
                "browser_name": browser_name,
                "tab_id": tab_id,
                "window_id": window_id,
                "url": page_url,
                "title": page_title,
                "visible_text": updated_visible_text,
                "elements": [
                    {"tag": "input", "label": "Email address or mobile number", "type": "text"},
                    {"tag": "input", "label": "Password", "type": "password"},
                    {"tag": "button", "label": "Submit", "type": "submit"},
                ],
            }
        )
        bridge.complete_command(
            str(command.get("command_id") or ""),
            status="completed",
            session_id=session_id,
            detail="Browser extension click completed.",
            evidence={
                "label": label,
                "session_id": session_id,
                "window_title": page_title,
                "tag": "button",
                "matched_text": label,
                "post_action": {
                    "observed": True,
                    "ui_changed": True,
                    "summary": "Dialog is visible on the workflow fixture page.",
                    "visible_text": updated_visible_text,
                    "page_hint": page_title,
                    "confidence": 0.96,
                    "model": "browser_extension",
                    "detail": "",
                },
                "via": "browser_extension",
                "model": "browser_extension",
            },
        )

    def _complete_extension_fill_command(
        self,
        *,
        session_id: str,
        browser_name: str,
        tab_id: int,
        window_id: int,
        page_url: str,
        page_title: str,
        command: dict[str, Any],
    ) -> None:
        bridge = self.tool_manager.browser_extension_bridge
        payload = dict(command.get("payload") or {})
        label = str(payload.get("label") or "").strip() or "Email"
        value = str(payload.get("value") or "").strip() or "demo@example.com"
        submitted = bool(payload.get("submit"))
        updated_visible_text = (
            "JARVIS Browser Workflow Fixture Modal submitted "
            f"Email address or mobile number {value}"
        )
        bridge.update_session(
            {
                "session_id": session_id,
                "browser_name": browser_name,
                "tab_id": tab_id,
                "window_id": window_id,
                "url": page_url,
                "title": page_title,
                "visible_text": updated_visible_text,
                "elements": [
                    {"tag": "input", "label": "Email address or mobile number", "type": "text"},
                    {"tag": "button", "label": "Submit", "type": "submit"},
                ],
            }
        )
        bridge.complete_command(
            str(command.get("command_id") or ""),
            status="completed",
            session_id=session_id,
            detail="Browser extension fill completed.",
            evidence={
                "label": label,
                "value": value,
                "submitted": submitted,
                "session_id": session_id,
                "window_title": page_title,
                "tag": "input",
                "field_type": "text",
                "post_action": {
                    "observed": True,
                    "ui_changed": True,
                    "summary": "Email field was updated on the workflow fixture page.",
                    "visible_text": updated_visible_text,
                    "page_hint": page_title,
                    "confidence": 0.96,
                    "model": "browser_extension",
                    "detail": "",
                },
                "via": "browser_extension",
                "model": "browser_extension",
            },
        )

    def _update_browser_extension_session(
        self,
        *,
        session_id: str,
        browser_name: str = "coccoc",
        tab_id: int = 0,
        window_id: int = 0,
        page_url: str,
        page_title: str,
        visible_text: str,
        elements: list[dict[str, Any]],
    ) -> None:
        self.tool_manager.browser_extension_bridge.update_session(
            {
                "session_id": session_id,
                "browser_name": browser_name,
                "tab_id": tab_id,
                "window_id": window_id,
                "url": page_url,
                "title": page_title,
                "visible_text": visible_text,
                "elements": elements,
            }
        )

    def _write_browser_fixture(self) -> Path:
        fixture_path = self.outputs_dir / "software_interaction_fixture.html"
        fixture_path.parent.mkdir(parents=True, exist_ok=True)
        fixture_path.write_text(
            "\n".join(
                [
                    "<html>",
                    "<head><title>JARVIS Browser Fixture</title></head>",
                    "<body>",
                    "<main>",
                    "<h1>software interaction benchmark fixture</h1>",
                    "<button type='button'>Open modal</button>",
                    "<label>Email address or mobile number<input type='text' /></label>",
                    "<label>Password<input type='password' /></label>",
                    "<button type='submit'>Create new account</button>",
                    "</main>",
                    "</body>",
                    "</html>",
                ]
            ),
            encoding="utf-8",
        )
        return fixture_path

    def _wait_for_window(self, window_title: str, *, timeout_seconds: float) -> dict[str, Any]:
        deadline = time.monotonic() + timeout_seconds
        latest: dict[str, Any] = {
            "status": "failed",
            "output": {"evidence": {"window_count": 0}},
        }
        while time.monotonic() < deadline:
            latest = self._execute_confirmed(
                ToolActionRequest(
                    adapter_name="gui",
                    action="list_windows",
                    target=window_title,
                    timeout_seconds=15,
                )
            )
            evidence = ((latest.get("output") or {}).get("evidence") or {})
            if latest.get("status") == "completed" and int(evidence.get("window_count") or 0) > 0:
                return latest
            time.sleep(0.5)
        return latest

    def _send_keys_until_fixture_updates(
        self,
        *,
        window_title: str,
        state_path: Path,
        typed_text: str,
        timeout_seconds: float,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        deadline = time.monotonic() + timeout_seconds
        latest_result: dict[str, Any] = {"status": "failed"}
        latest_state: dict[str, Any] | None = self._read_json_state(state_path)
        while time.monotonic() < deadline:
            latest_result = self._execute_confirmed(
                ToolActionRequest(
                    adapter_name="gui",
                    action="send_keys",
                    target=window_title,
                    parameters={"keys": typed_text, "pause_ms": 800},
                    timeout_seconds=15,
                )
            )
            latest_state = self._wait_for_json_state(
                state_path,
                timeout_seconds=3.0,
                predicate=lambda payload: str(payload.get("text") or "") == typed_text,
            )
            if isinstance(latest_state, dict) and str(latest_state.get("text") or "") == typed_text:
                return latest_result, latest_state
            current_state = self._read_json_state(state_path)
            if isinstance(current_state, dict) and str(current_state.get("text") or ""):
                return latest_result, current_state
            time.sleep(0.75)
        return latest_result, latest_state

    def _wait_for_json_state(
        self,
        path: Path,
        *,
        timeout_seconds: float,
        predicate: Callable[[dict[str, Any]], bool],
    ) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout_seconds
        latest: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            if path.exists():
                try:
                    payload = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    payload = None
                if isinstance(payload, dict):
                    latest = payload
                    if predicate(payload):
                        return payload
            time.sleep(0.25)
        return latest

    def _read_json_state(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _select_gui_python(self) -> Path:
        current = Path(sys.executable).resolve()
        pythonw = current.with_name("pythonw.exe")
        return pythonw if pythonw.exists() else current

    def _force_stop_process(self, pid: int) -> None:
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                f"Stop-Process -Id {pid} -Force -ErrorAction SilentlyContinue",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            timeout=10,
        )

    def _case(self, case_id: str, ok: bool, detail: str) -> SoftwareInteractionCaseResult:
        return SoftwareInteractionCaseResult(case_id=case_id, status="pass" if ok else "fail", detail=detail)

    def _write_report(self, *, items: list[SoftwareInteractionCaseResult], overall_status: str) -> str:
        path = self.outputs_dir / f"software_interaction_benchmark_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
        lines = [
            "# Software Interaction Benchmark",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Passed cases: `{sum(1 for item in items if item.status == 'pass')}/{len(items)}`",
            "",
        ]
        for item in items:
            lines.extend(
                [
                    f"## {item.case_id}",
                    "",
                    f"- Status: `{item.status}`",
                    f"- Detail: {item.detail}",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)
