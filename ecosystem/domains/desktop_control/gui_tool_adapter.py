"""GUI / desktop shell tool adapter — G5 split from ``software_tools``."""

from __future__ import annotations

import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings

from .gui_broker import GuiBrokerClient
from .software_tool_constants import GUI_ACTIONS, WINDOWED_BROWSER_EXECUTABLES
from .software_tool_helpers import _with_desktop_safety_event
from .software_tool_models import ToolActionRequest, ToolAdapterRuntime


class GuiToolAdapter(ToolAdapterRuntime):
    def __init__(
        self,
        *,
        outputs_dir: Path,
        state_dir: Path | None = None,
        prefer_broker: bool = True,
        broker_client: GuiBrokerClient | None = None,
    ) -> None:
        self.outputs_dir = outputs_dir
        self.state_dir = state_dir or get_settings().state_dir
        self.prefer_broker = prefer_broker
        self._launched_processes: dict[int, subprocess.Popen[Any]] = {}
        self.broker_client = broker_client or GuiBrokerClient(state_dir=self.state_dir)

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in GUI_ACTIONS:
            raise ValueError(f"Unsupported gui action: {action}")
        preview: dict[str, Any] = {
            "adapter_name": "gui",
            "action": action,
            "target": request.target,
            "parameters": dict(request.parameters or {}),
        }
        if action == "open_path":
            path = self._resolve_open_path(request)
            preview["path"] = str(path)
            preview["exists"] = path.exists()
            preview["path_kind"] = "directory" if path.exists() and path.is_dir() else "file"
        if action == "capture_screen":
            preview["output_path"] = str(self._capture_output_path(request.parameters))
        if action == "ocr_image":
            preview["image_path"] = str(self._resolve_image_path(request))
        if action == "terminate_process":
            preview["pid"] = self._resolve_pid(request)
        if action == "click_point":
            x, y = self._resolve_click_point(request)
            preview["x"] = x
            preview["y"] = y
        if action == "send_keys":
            window_title = str(request.target or request.parameters.get("window_title") or "").strip()
            preview["window_title"] = window_title
            if window_title and (
                (not request.policy_approved and not request.confirmed)
                or (request.confirmed and bool(request.confirmation_token))
            ):
                matched = self._enumerate_windows(timeout_seconds=min(5, max(1, int(request.timeout_seconds or 5))))
                lowered = window_title.lower()
                selected_window = next((item for item in matched if lowered in str(item.get("window_title") or "").lower()), None)
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
        return preview

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = getattr(request, "_preview", None)
        if not isinstance(preview, dict):
            preview = self.preview(request)
        action = preview["action"]
        timeout_seconds = max(1, int(request.timeout_seconds or 30))
        if self.prefer_broker and self.broker_client.is_available():
            return self._execute_via_broker(request, preview=preview, timeout_seconds=timeout_seconds)
        if action == "open_path":
            return self._open_path(request, timeout_seconds=timeout_seconds)
        if action == "launch_process":
            return self._launch_process(request, timeout_seconds=timeout_seconds)
        if action == "list_windows":
            return self._list_windows(request, timeout_seconds=timeout_seconds)
        if action == "capture_screen":
            return self._capture_screen(request, timeout_seconds=timeout_seconds)
        if action == "send_keys":
            return self._send_keys(request, timeout_seconds=timeout_seconds)
        if action == "activate_window":
            return self._activate_window(request, timeout_seconds=timeout_seconds)
        if action == "click_point":
            return self._click_point(request, timeout_seconds=timeout_seconds)
        if action == "ocr_image":
            return self._ocr_image(request, timeout_seconds=timeout_seconds)
        if action == "terminate_process":
            return self._terminate_process(request, timeout_seconds=timeout_seconds)
        raise ValueError(f"Unsupported gui action: {action}")

    def broker_snapshot(self) -> dict[str, Any]:
        return self.broker_client.snapshot()

    def _execute_via_broker(
        self,
        request: ToolActionRequest,
        *,
        preview: dict[str, Any],
        timeout_seconds: int,
    ) -> dict[str, Any]:
        payload = {
            "action": str(preview["action"]),
            "target": request.target,
            "parameters": dict(request.parameters or {}),
            "timeout_seconds": timeout_seconds,
        }
        if preview["action"] == "open_path":
            payload["parameters"]["path"] = preview["path"]
        if preview["action"] == "capture_screen":
            payload["parameters"]["output_path"] = preview["output_path"]
        if preview["action"] == "ocr_image":
            payload["parameters"]["image_path"] = preview["image_path"]
        if preview["action"] == "terminate_process":
            payload["parameters"]["pid"] = preview["pid"]
        if preview["action"] == "click_point":
            payload["parameters"]["x"] = preview["x"]
            payload["parameters"]["y"] = preview["y"]
        response = self.broker_client.submit(payload, timeout_seconds=timeout_seconds + 10)
        return {
            "status": str(response.get("status") or "failed"),
            "detail": str(response.get("detail") or "GUI broker returned no detail."),
            "evidence": dict(response.get("evidence") or {}),
            "failure_category": response.get("failure_category"),
        }

    def _open_path(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        del timeout_seconds
        path = self._resolve_open_path(request)
        if not path.exists():
            return {
                "status": "blocked",
                "detail": f"Path does not exist: {path}",
                "evidence": {"path": str(path)},
                "failure_category": "verification_failed",
            }
        if os.name == "nt" and hasattr(os, "startfile"):
            os.startfile(str(path))  # type: ignore[attr-defined]
            return {
                "status": "completed",
                "detail": "GUI path open request issued.",
                "evidence": {
                    "path": str(path),
                    "path_kind": "directory" if path.is_dir() else "file",
                    "launcher": "windows_shell",
                    "opened": True,
                },
            }
        command = ["xdg-open", str(path)]
        process = subprocess.Popen(command, cwd=str(path.parent if path.is_file() else path))
        return {
            "status": "completed",
            "detail": "GUI path open request issued.",
            "evidence": {
                "path": str(path),
                "path_kind": "directory" if path.is_dir() else "file",
                "launcher": "subprocess",
                "opened": True,
                "pid": process.pid,
                "command": command,
            },
        }

    def _launch_process(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        command = str(request.target or request.parameters.get("command") or "").strip()
        if not command:
            raise ValueError("GUI launch_process requires a command target")
        args = [str(item) for item in (request.parameters.get("args") or [])]
        process = subprocess.Popen([command, *args], cwd=str(get_settings().root_dir))
        self._launched_processes[process.pid] = process
        evidence = {"pid": process.pid, "command": [command, *args]}
        if self._should_expect_visible_window(command, request.parameters):
            matched_windows = self._wait_for_visible_window(
                process_names=self._expected_window_process_names(command, request.parameters),
                timeout_seconds=min(timeout_seconds, 6),
            )
            evidence["window_count"] = len(matched_windows)
            if matched_windows:
                evidence["items"] = matched_windows[:5]
            else:
                return {
                    "status": "blocked",
                    "detail": (
                        "GUI process launch request completed but no visible window appeared. "
                        "The GUI broker is likely not attached to the active desktop session."
                    ),
                    "evidence": _with_desktop_safety_event(
                        evidence,
                        safety_event="desktop_session_detached",
                    ),
                    "failure_category": "verification_failed",
                }
        return {
            "status": "completed",
            "detail": "GUI process launched.",
            "evidence": evidence,
        }

    def _list_windows(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        filter_title = str(request.target or request.parameters.get("window_title_contains") or "").strip()
        normalized_items = self._enumerate_windows(timeout_seconds=timeout_seconds)
        if filter_title:
            lowered = filter_title.lower()
            normalized_items = [
                item for item in normalized_items if lowered in item["window_title"].lower()
            ]
            if not normalized_items:
                app_activate_result = self._try_app_activate(filter_title, timeout_seconds=timeout_seconds)
                if app_activate_result:
                    normalized_items = [
                        {
                            "id": 0,
                            "process_id": 0,
                            "window_handle": "",
                            "process_name": "unknown",
                            "window_title": filter_title,
                            "discovery_mode": "app_activate",
                        }
                    ]
        return {
            "status": "completed",
            "detail": "GUI window enumeration completed.",
            "evidence": {"window_count": len(normalized_items), "items": normalized_items},
        }

    def _enumerate_windows(self, *, timeout_seconds: int) -> list[dict[str, Any]]:
        script = """
if (-not ("WindowEnumerator" -as [type])) {
    Add-Type @"
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

public class WindowInfo {
    public int Id { get; set; }
    public int ProcessId { get; set; }
    public string WindowHandle { get; set; }
    public string ProcessName { get; set; }
    public string MainWindowTitle { get; set; }
}

public static class WindowEnumerator {
    private delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool EnumWindows(EnumWindowsProc lpEnumFunc, IntPtr lParam);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    private static extern int GetWindowTextLength(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr hWnd);

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    public static List<WindowInfo> GetWindows() {
        List<WindowInfo> items = new List<WindowInfo>();
        EnumWindows(delegate (IntPtr hWnd, IntPtr lParam) {
            if (!IsWindowVisible(hWnd)) {
                return true;
            }

            int length = GetWindowTextLength(hWnd);
            if (length <= 0) {
                return true;
            }

            StringBuilder builder = new StringBuilder(length + 1);
            GetWindowText(hWnd, builder, builder.Capacity);
            string title = builder.ToString();
            if (string.IsNullOrWhiteSpace(title)) {
                return true;
            }

            int pid;
            GetWindowThreadProcessId(hWnd, out pid);
            string processName = "";
            try {
                processName = Process.GetProcessById(pid).ProcessName;
            } catch {
                processName = "";
            }

            items.Add(new WindowInfo {
                Id = pid,
                ProcessId = pid,
                WindowHandle = hWnd.ToInt64().ToString("X"),
                ProcessName = processName,
                MainWindowTitle = title
            });
            return true;
        }, IntPtr.Zero);
        return items;
    }
}
"@
}
$items = [WindowEnumerator]::GetWindows()
$items | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        items = payload if isinstance(payload, list) else ([payload] if payload else [])
        return [
            {
                "id": int(item.get("Id") or 0),
                "process_id": int(item.get("ProcessId") or item.get("Id") or 0),
                "window_handle": str(item.get("WindowHandle") or "").strip(),
                "process_name": str(item.get("ProcessName") or ""),
                "window_title": str(item.get("MainWindowTitle") or ""),
            }
            for item in items
            if isinstance(item, dict)
        ]

    def _should_expect_visible_window(self, command: str, parameters: dict[str, Any]) -> bool:
        if bool(parameters.get("expect_window")):
            return True
        return Path(command).stem.lower() in WINDOWED_BROWSER_EXECUTABLES

    def _expected_window_process_names(self, command: str, parameters: dict[str, Any]) -> set[str]:
        explicit_names = {
            str(item).strip().lower()
            for item in (parameters.get("window_process_names") or [])
            if str(item).strip()
        }
        if explicit_names:
            return explicit_names
        stem = Path(command).stem.lower()
        return {stem} if stem else set()

    def _wait_for_visible_window(self, *, process_names: set[str], timeout_seconds: int) -> list[dict[str, Any]]:
        deadline = time.monotonic() + max(1, timeout_seconds)
        while time.monotonic() < deadline:
            items = self._enumerate_windows(timeout_seconds=min(2, max(1, timeout_seconds)))
            matched = [
                item
                for item in items
                if not process_names or item["process_name"].lower() in process_names
            ]
            if matched:
                return matched
            time.sleep(0.4)
        return []

    def _capture_screen(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        output_path = self._capture_output_path(request.parameters)
        escaped_path = self._ps_single_quote(str(output_path))
        max_width = max(0, int(request.parameters.get("max_width") or 0))
        max_height = max(0, int(request.parameters.get("max_height") or 0))
        script = f"""
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$bounds = [System.Windows.Forms.SystemInformation]::VirtualScreen
$bitmap = New-Object System.Drawing.Bitmap $bounds.Width, $bounds.Height
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.CopyFromScreen($bounds.Left, $bounds.Top, 0, 0, $bitmap.Size)
$targetBitmap = $bitmap
$savedWidth = $bounds.Width
$savedHeight = $bounds.Height
$scale = 1.0
$maxWidth = {max_width}
$maxHeight = {max_height}
if (($maxWidth -gt 0 -or $maxHeight -gt 0) -and ($bounds.Width -gt 0) -and ($bounds.Height -gt 0)) {{
    $widthScale = if ($maxWidth -gt 0) {{ [double]$maxWidth / [double]$bounds.Width }} else {{ 1.0 }}
    $heightScale = if ($maxHeight -gt 0) {{ [double]$maxHeight / [double]$bounds.Height }} else {{ 1.0 }}
    $scale = [Math]::Min($widthScale, $heightScale)
    if ($scale -lt 1.0) {{
        $savedWidth = [Math]::Max(1, [int][Math]::Round($bounds.Width * $scale))
        $savedHeight = [Math]::Max(1, [int][Math]::Round($bounds.Height * $scale))
        $resizedBitmap = New-Object System.Drawing.Bitmap $savedWidth, $savedHeight
        $resizeGraphics = [System.Drawing.Graphics]::FromImage($resizedBitmap)
        $resizeGraphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $resizeGraphics.DrawImage($bitmap, 0, 0, $savedWidth, $savedHeight)
        $resizeGraphics.Dispose()
        $targetBitmap = $resizedBitmap
    }} else {{
        $scale = 1.0
    }}
}}
$targetBitmap.Save('{escaped_path}', [System.Drawing.Imaging.ImageFormat]::Png)
$graphics.Dispose()
$bitmap.Dispose()
if ($targetBitmap -ne $bitmap) {{
    $targetBitmap.Dispose()
}}
@{{
    path = '{escaped_path}'
    width = $bounds.Width
    height = $bounds.Height
    saved_width = $savedWidth
    saved_height = $savedHeight
    scale = $scale
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        return {
            "status": "completed",
            "detail": "GUI screen capture completed.",
            "evidence": {
                "screenshot_path": str(payload.get("path") or output_path),
                "width": int(payload.get("width") or 0),
                "height": int(payload.get("height") or 0),
                "saved_width": int(payload.get("saved_width") or payload.get("width") or 0),
                "saved_height": int(payload.get("saved_height") or payload.get("height") or 0),
                "scale": float(payload.get("scale") or 1.0),
            },
        }

    def _send_keys(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        window_title = str(request.target or request.parameters.get("window_title") or "").strip()
        keys = str(request.parameters.get("keys") or "").strip()
        allow_active_window_fallback = bool(request.parameters.get("allow_active_window_fallback"))
        require_target_match = bool(request.parameters.get("require_target_match", bool(window_title)))
        expected_process_id = int(request.parameters.get("expected_process_id") or 0)
        expected_window_handle = str(request.parameters.get("expected_window_handle") or "").strip()
        if not window_title and not allow_active_window_fallback:
            raise ValueError("GUI send_keys requires a window_title target")
        if not keys:
            raise ValueError("GUI send_keys requires keys")
        pause_ms = max(100, int(request.parameters.get("pause_ms") or 250))
        escaped_title = self._ps_single_quote(window_title)
        escaped_keys = self._ps_single_quote(keys)
        script = f"""
if (-not ("WindowInspector" -as [type])) {{
    Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class WindowInspector {{
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern int GetWindowTextLength(IntPtr hWnd);

    public static string ForegroundWindowTitle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        int length = GetWindowTextLength(handle);
        StringBuilder builder = new StringBuilder(Math.Max(length + 1, 512));
        GetWindowText(handle, builder, builder.Capacity);
        return builder.ToString();
    }}

    public static string ForegroundWindowHandle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        return handle.ToInt64().ToString("X");
    }}

    public static int ForegroundProcessId() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return 0;
        }}
        int processId;
        GetWindowThreadProcessId(handle, out processId);
        return processId;
    }}
}}
"@
}}
$shell = New-Object -ComObject WScript.Shell
${"allowFallback"} = ${str(allow_active_window_fallback).lower()}
$requireTargetMatch = ${str(require_target_match).lower()}
$expectedProcessId = {expected_process_id}
$expectedWindowHandle = '{self._ps_single_quote(expected_window_handle)}'
$activated = $false
if ('{escaped_title}') {{
    $activated = $shell.AppActivate('{escaped_title}')
}}
if (-not $activated -and -not $allowFallback) {{
    throw 'Window not found'
}}
Start-Sleep -Milliseconds {pause_ms}
$activeWindowTitle = [WindowInspector]::ForegroundWindowTitle()
$activeWindowHandle = [WindowInspector]::ForegroundWindowHandle()
$activeProcessId = [WindowInspector]::ForegroundProcessId()
$targetMatched = $true
if ($requireTargetMatch -and '{escaped_title}') {{
    $targetMatched = $activeWindowTitle -like ('*' + '{escaped_title}' + '*')
}}
if ($targetMatched -and $expectedWindowHandle) {{
    $targetMatched = $activeWindowHandle -eq $expectedWindowHandle
}}
if ($targetMatched -and $expectedProcessId -gt 0) {{
    $targetMatched = $activeProcessId -eq $expectedProcessId
}}
if ($targetMatched) {{
    $shell.SendKeys('{escaped_keys}')
}}
@{{
    window_title = '{escaped_title}'
    keys = '{escaped_keys}'
    activated = $activated
    used_active_window_fallback = (-not $activated -and $allowFallback)
    active_window_title = $activeWindowTitle
    active_window_handle = $activeWindowHandle
    active_process_id = $activeProcessId
    expected_window_handle = $expectedWindowHandle
    expected_process_id = $expectedProcessId
    target_matched = $targetMatched
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        evidence = {
            "window_title": str(payload.get("window_title") or window_title),
            "keys": str(payload.get("keys") or keys),
            "activated": bool(payload.get("activated", False)),
            "used_active_window_fallback": bool(payload.get("used_active_window_fallback", False)),
            "active_window_title": str(payload.get("active_window_title") or "").strip(),
            "active_window_handle": str(payload.get("active_window_handle") or "").strip(),
            "active_process_id": int(payload.get("active_process_id") or 0),
            "expected_window_title": window_title,
            "expected_window_handle": str(payload.get("expected_window_handle") or expected_window_handle).strip(),
            "expected_process_id": int(payload.get("expected_process_id") or expected_process_id or 0),
            "target_matched": bool(payload.get("target_matched", not require_target_match)),
        }
        if require_target_match and not evidence["target_matched"]:
            retry_result = self._retry_send_keys_after_refocus(
                request=request,
                timeout_seconds=timeout_seconds,
            )
            if retry_result is not None:
                retry_evidence = dict((retry_result.get("evidence") or {}))
                retry_evidence["refocus_attempted"] = True
                retry_result["evidence"] = retry_evidence
                return retry_result
            evidence["refocus_attempted"] = False
            return {
                "status": "blocked",
                "detail": "Refused to send keys because the active window did not match the requested target.",
                "evidence": _with_desktop_safety_event(
                    evidence,
                    safety_event="foreground_window_mismatch",
                ),
                "failure_category": "verification_failed",
            }
        return {
            "status": "completed",
            "detail": "GUI key sequence sent.",
            "evidence": evidence,
        }

    def _activate_window(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        window_title = str(request.target or request.parameters.get("window_title") or "").strip()
        if not window_title:
            raise ValueError("GUI activate_window requires a window_title target")
        escaped_title = self._ps_single_quote(window_title)
        script = f"""
if (-not ("WindowInspector" -as [type])) {{
    Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class WindowInspector {{
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern int GetWindowTextLength(IntPtr hWnd);

    public static string ForegroundWindowTitle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        int length = GetWindowTextLength(handle);
        StringBuilder builder = new StringBuilder(Math.Max(length + 1, 512));
        GetWindowText(handle, builder, builder.Capacity);
        return builder.ToString();
    }}

    public static string ForegroundWindowHandle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        return handle.ToInt64().ToString("X");
    }}

    public static int ForegroundProcessId() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return 0;
        }}
        int processId;
        GetWindowThreadProcessId(handle, out processId);
        return processId;
    }}
}}
"@
}}
$shell = New-Object -ComObject WScript.Shell
if (-not $shell.AppActivate('{escaped_title}')) {{
    throw 'Window not found'
}}
Start-Sleep -Milliseconds 200
$activeWindowTitle = [WindowInspector]::ForegroundWindowTitle()
$activeWindowHandle = [WindowInspector]::ForegroundWindowHandle()
$activeProcessId = [WindowInspector]::ForegroundProcessId()
$targetMatched = $activeWindowTitle -like ('*' + '{escaped_title}' + '*')
@{{ window_title = '{escaped_title}'; activated = $true; active_window_title = $activeWindowTitle; active_window_handle = $activeWindowHandle; active_process_id = $activeProcessId; target_matched = $targetMatched }} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        evidence = {
            "window_title": str(payload.get("window_title") or window_title),
            "activated": bool(payload.get("activated", True)),
            "active_window_title": str(payload.get("active_window_title") or "").strip(),
            "active_window_handle": str(payload.get("active_window_handle") or "").strip(),
            "active_process_id": int(payload.get("active_process_id") or 0),
            "target_matched": bool(payload.get("target_matched", True)),
        }
        if not evidence["target_matched"]:
            return {
                "status": "blocked",
                "detail": "Refused to continue because the requested window was not foreground after activation.",
                "evidence": _with_desktop_safety_event(
                    evidence,
                    safety_event="foreground_window_mismatch",
                ),
                "failure_category": "verification_failed",
            }
        return {
            "status": "completed",
            "detail": "GUI window activated.",
            "evidence": evidence,
        }

    def _click_point(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        x, y = self._resolve_click_point(request)
        pause_ms = max(50, int(request.parameters.get("pause_ms") or 120))
        expected_window_title = str(request.parameters.get("expected_window_title") or "").strip()
        require_target_match = bool(request.parameters.get("require_target_match", bool(expected_window_title)))
        expected_process_id = int(request.parameters.get("expected_process_id") or 0)
        expected_window_handle = str(request.parameters.get("expected_window_handle") or "").strip()
        escaped_expected_title = self._ps_single_quote(expected_window_title)
        script = f"""
if (-not ("MouseOps" -as [type])) {{
    Add-Type @"
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class MouseOps {{
    [DllImport("user32.dll")]
    public static extern bool SetCursorPos(int X, int Y);

    [DllImport("user32.dll")]
    public static extern void mouse_event(uint dwFlags, uint dx, uint dy, uint dwData, UIntPtr dwExtraInfo);

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out int processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int count);

    [DllImport("user32.dll")]
    public static extern int GetWindowTextLength(IntPtr hWnd);

    public static string ForegroundWindowTitle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        int length = GetWindowTextLength(handle);
        StringBuilder builder = new StringBuilder(Math.Max(length + 1, 512));
        GetWindowText(handle, builder, builder.Capacity);
        return builder.ToString();
    }}

    public static string ForegroundWindowHandle() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return "";
        }}
        return handle.ToInt64().ToString("X");
    }}

    public static int ForegroundProcessId() {{
        IntPtr handle = GetForegroundWindow();
        if (handle == IntPtr.Zero) {{
            return 0;
        }}
        int processId;
        GetWindowThreadProcessId(handle, out processId);
        return processId;
    }}
}}
"@
}}
[string]$expectedWindowTitle = '{escaped_expected_title}'
[string]$expectedWindowHandle = '{self._ps_single_quote(expected_window_handle)}'
[int]$expectedProcessId = {expected_process_id}
[bool]$requireTargetMatch = ${str(require_target_match).lower()}
$activeWindowTitle = [MouseOps]::ForegroundWindowTitle()
$activeWindowHandle = [MouseOps]::ForegroundWindowHandle()
$activeProcessId = [MouseOps]::ForegroundProcessId()
$targetMatched = $true
if ($requireTargetMatch -and $expectedWindowTitle) {{
    $targetMatched = $activeWindowTitle -like ('*' + $expectedWindowTitle + '*')
}}
if ($targetMatched -and $expectedWindowHandle) {{
    $targetMatched = $activeWindowHandle -eq $expectedWindowHandle
}}
if ($targetMatched -and $expectedProcessId -gt 0) {{
    $targetMatched = $activeProcessId -eq $expectedProcessId
}}
[bool]$clicked = $false
if ($targetMatched) {{
[MouseOps]::SetCursorPos({x}, {y}) | Out-Null
Start-Sleep -Milliseconds {pause_ms}
[MouseOps]::mouse_event(0x0002, 0, 0, 0, [UIntPtr]::Zero)
Start-Sleep -Milliseconds 60
[MouseOps]::mouse_event(0x0004, 0, 0, 0, [UIntPtr]::Zero)
$clicked = $true
}}
@{{ x = {x}; y = {y}; clicked = $clicked; active_window_title = $activeWindowTitle; active_window_handle = $activeWindowHandle; active_process_id = $activeProcessId; expected_window_title = $expectedWindowTitle; expected_window_handle = $expectedWindowHandle; expected_process_id = $expectedProcessId; target_matched = $targetMatched }} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        evidence = {
            "x": int(payload.get("x") or x),
            "y": int(payload.get("y") or y),
            "clicked": bool(payload.get("clicked", True)),
            "active_window_title": str(payload.get("active_window_title") or "").strip(),
            "active_window_handle": str(payload.get("active_window_handle") or "").strip(),
            "active_process_id": int(payload.get("active_process_id") or 0),
            "expected_window_title": str(payload.get("expected_window_title") or expected_window_title),
            "expected_window_handle": str(payload.get("expected_window_handle") or expected_window_handle).strip(),
            "expected_process_id": int(payload.get("expected_process_id") or expected_process_id or 0),
            "target_matched": bool(payload.get("target_matched", not require_target_match)),
        }
        if require_target_match and not evidence["target_matched"]:
            retry_result = self._retry_click_point_after_refocus(
                request=request,
                timeout_seconds=timeout_seconds,
            )
            if retry_result is not None:
                retry_evidence = dict((retry_result.get("evidence") or {}))
                retry_evidence["refocus_attempted"] = True
                retry_result["evidence"] = retry_evidence
                return retry_result
            evidence["refocus_attempted"] = False
            return {
                "status": "blocked",
                "detail": "Refused to click because the active window did not match the requested target.",
                "evidence": _with_desktop_safety_event(
                    evidence,
                    safety_event="foreground_window_mismatch",
                ),
                "failure_category": "verification_failed",
            }
        return {
            "status": "completed",
            "detail": "GUI point click completed.",
            "evidence": evidence,
        }

    def _retry_send_keys_after_refocus(
        self,
        *,
        request: ToolActionRequest,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        parameters = dict(request.parameters or {})
        if bool(parameters.get("_refocus_retry")):
            return None
        window_title = str(request.target or parameters.get("window_title") or "").strip()
        refocus = self._refocus_window_for_retry(window_title=window_title, timeout_seconds=timeout_seconds)
        if refocus is None or str(refocus.get("status") or "").strip() != "completed":
            return None
        retry_parameters = dict(parameters)
        retry_parameters["_refocus_retry"] = True
        retry_request = ToolActionRequest(
            adapter_name=request.adapter_name,
            action=request.action,
            target=request.target,
            parameters=retry_parameters,
            dry_run=request.dry_run,
            confirmed=request.confirmed,
            policy_approved=request.policy_approved,
            confirmation_token=request.confirmation_token,
            timeout_seconds=request.timeout_seconds,
        )
        retry_result = self._send_keys(retry_request, timeout_seconds=timeout_seconds)
        retry_evidence = dict((retry_result.get("evidence") or {}))
        retry_evidence["refocus_result"] = {
            "status": str(refocus.get("status") or ""),
            "detail": str(refocus.get("detail") or ""),
            "target_matched": bool(((refocus.get("evidence") or {}).get("target_matched"))),
        }
        retry_result["evidence"] = retry_evidence
        if str(retry_result.get("status") or "").strip() == "completed":
            retry_result["detail"] = "GUI key sequence sent after refocusing the requested window."
        return retry_result

    def _retry_click_point_after_refocus(
        self,
        *,
        request: ToolActionRequest,
        timeout_seconds: int,
    ) -> dict[str, Any] | None:
        parameters = dict(request.parameters or {})
        if bool(parameters.get("_refocus_retry")):
            return None
        expected_window_title = str(parameters.get("expected_window_title") or "").strip()
        refocus = self._refocus_window_for_retry(window_title=expected_window_title, timeout_seconds=timeout_seconds)
        if refocus is None or str(refocus.get("status") or "").strip() != "completed":
            return None
        retry_parameters = dict(parameters)
        retry_parameters["_refocus_retry"] = True
        retry_request = ToolActionRequest(
            adapter_name=request.adapter_name,
            action=request.action,
            target=request.target,
            parameters=retry_parameters,
            dry_run=request.dry_run,
            confirmed=request.confirmed,
            policy_approved=request.policy_approved,
            confirmation_token=request.confirmation_token,
            timeout_seconds=request.timeout_seconds,
        )
        retry_result = self._click_point(retry_request, timeout_seconds=timeout_seconds)
        retry_evidence = dict((retry_result.get("evidence") or {}))
        retry_evidence["refocus_result"] = {
            "status": str(refocus.get("status") or ""),
            "detail": str(refocus.get("detail") or ""),
            "target_matched": bool(((refocus.get("evidence") or {}).get("target_matched"))),
        }
        retry_result["evidence"] = retry_evidence
        if str(retry_result.get("status") or "").strip() == "completed":
            retry_result["detail"] = "GUI point click completed after refocusing the requested window."
        return retry_result

    def _refocus_window_for_retry(self, *, window_title: str, timeout_seconds: int) -> dict[str, Any] | None:
        if not str(window_title or "").strip():
            return None
        return self._activate_window(
            ToolActionRequest(
                adapter_name="gui",
                action="activate_window",
                target=window_title,
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            ),
            timeout_seconds=timeout_seconds,
        )

    def _ocr_image(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        image_path = self._resolve_image_path(request)
        escaped_path = self._ps_single_quote(str(image_path))
        script = f"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
function Invoke-WinRtAsync($operation, $resultType) {{
    $method = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1
    }})[0]
    $task = $method.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.Wait()
    return $task.Result
}}
$path = '{escaped_path}'
$file = Invoke-WinRtAsync ([Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime])
$stream = Invoke-WinRtAsync ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime])
$decoder = Invoke-WinRtAsync ([Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime])
$bitmap = Invoke-WinRtAsync ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime])
$engine = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {{
    throw 'Windows OCR engine is not available.'
}}
$ocr = Invoke-WinRtAsync ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult, Windows.Media.Ocr, ContentType=WindowsRuntime])
$ocrText = [string]$ocr.Text
$lineCount = if ($null -ne $ocr.Lines) {{ @($ocr.Lines).Count }} else {{ 0 }}
@{{
    text = $ocrText
    line_count = $lineCount
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        return {
            "status": "completed",
            "detail": "GUI OCR completed.",
            "evidence": {
                "image_path": str(image_path),
                "text": str(payload.get("text") or ""),
                "line_count": int(payload.get("line_count") or 0),
                "engine": "windows_ocr",
            },
        }

    def _terminate_process(self, request: ToolActionRequest, *, timeout_seconds: int) -> dict[str, Any]:
        pid = self._resolve_pid(request)
        launched = self._launched_processes.get(pid)
        if launched is not None:
            if launched.poll() is None:
                launched.terminate()
                try:
                    launched.wait(timeout=timeout_seconds)
                except subprocess.TimeoutExpired:
                    launched.kill()
                    launched.wait(timeout=5)
            self._launched_processes.pop(pid, None)
            return {
                "status": "completed",
                "detail": "GUI process terminated.",
                "evidence": {
                    "pid": pid,
                    "terminated": True,
                    "return_code": launched.returncode,
                },
            }

        script = f"""
$process = Get-Process -Id {pid} -ErrorAction SilentlyContinue
if ($null -eq $process) {{
    throw 'Process not found'
}}
Stop-Process -Id {pid} -Force
@{{
    pid = {pid}
    terminated = $true
}} | ConvertTo-Json -Depth 4
""".strip()
        payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        return {
            "status": "completed",
            "detail": "GUI process terminated.",
            "evidence": {
                "pid": int(payload.get("pid") or pid),
                "terminated": bool(payload.get("terminated", True)),
            },
        }

    def _capture_output_path(self, parameters: dict[str, Any] | None) -> Path:
        requested = str((parameters or {}).get("output_path") or "").strip()
        if requested:
            candidate = Path(requested)
            if not candidate.is_absolute():
                candidate = self.outputs_dir / candidate
        else:
            candidate = self.outputs_dir / f"gui_capture_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.png"
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return candidate.resolve()

    def _resolve_pid(self, request: ToolActionRequest) -> int:
        raw_value = request.parameters.get("pid") if request.parameters else None
        if raw_value is None:
            raw_value = request.target
        try:
            pid = int(str(raw_value or "").strip())
        except ValueError as exc:
            raise ValueError("GUI terminate_process requires a numeric pid target") from exc
        if pid <= 0:
            raise ValueError("GUI terminate_process requires a numeric pid target")
        return pid

    def _resolve_click_point(self, request: ToolActionRequest) -> tuple[int, int]:
        x_raw = request.parameters.get("x") if request.parameters else None
        y_raw = request.parameters.get("y") if request.parameters else None
        if x_raw is None and y_raw is None and request.target:
            raw_target = str(request.target).strip()
            if "," in raw_target:
                x_part, y_part = raw_target.split(",", 1)
                x_raw = x_part
                y_raw = y_part
        try:
            x = int(str(x_raw or "").strip())
            y = int(str(y_raw or "").strip())
        except ValueError as exc:
            raise ValueError("GUI click_point requires numeric x and y parameters") from exc
        if x < 0 or y < 0:
            raise ValueError("GUI click_point requires non-negative x and y parameters")
        return x, y

    def _resolve_image_path(self, request: ToolActionRequest) -> Path:
        raw_path = str(request.parameters.get("image_path") or request.target or "").strip()
        if not raw_path:
            raise ValueError("GUI ocr_image requires an image_path target")
        image_path = Path(raw_path)
        if not image_path.is_absolute():
            image_path = (self.outputs_dir / image_path).resolve()
        if not image_path.exists():
            raise ValueError(f"GUI OCR image does not exist: {image_path}")
        return image_path

    def _resolve_open_path(self, request: ToolActionRequest) -> Path:
        raw_path = str(request.target or request.parameters.get("path") or "").strip()
        if not raw_path:
            raise ValueError("GUI open_path requires a path target")
        return Path(raw_path).expanduser()

    def _run_powershell_json(self, script: str, *, timeout_seconds: int) -> Any:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                script,
            ],
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
        stdout_text = self._decode_subprocess_output(completed.stdout).strip()
        stderr_text = self._decode_subprocess_output(completed.stderr).strip()
        if completed.returncode != 0:
            stderr = stderr_text or stdout_text or "unknown powershell failure"
            raise RuntimeError(stderr)
        raw = stdout_text
        if not raw:
            return {}
        return json.loads(raw)

    def _decode_subprocess_output(self, payload: bytes | str | None) -> str:
        if payload is None:
            return ""
        if isinstance(payload, str):
            return payload
        for encoding in ("utf-8", "utf-8-sig", "cp1252", "mbcs"):
            try:
                return payload.decode(encoding)
            except UnicodeDecodeError:
                continue
        return payload.decode("utf-8", errors="replace")

    def _ps_single_quote(self, value: str) -> str:
        return str(value).replace("'", "''")

    def _try_app_activate(self, window_title: str, *, timeout_seconds: int) -> bool:
        escaped_title = self._ps_single_quote(window_title)
        script = f"""
$shell = New-Object -ComObject WScript.Shell
@{{ matched = [bool]$shell.AppActivate('{escaped_title}') }} | ConvertTo-Json -Depth 4
""".strip()
        try:
            payload = self._run_powershell_json(script, timeout_seconds=timeout_seconds)
        except Exception:
            return False
        return bool(payload.get("matched"))
