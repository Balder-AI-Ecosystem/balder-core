from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class WindowsStartupLauncher:
    name: str
    path: str
    exists: bool
    active: bool
    launcher_state: str
    command_type: str
    content_preview: str | None


class WindowsStartupLauncherManager:
    DISABLED_MARKER = "rem JARVIS startup launcher disabled"

    def __init__(self, *, startup_dir: Path | None = None, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.startup_dir = startup_dir or self._default_startup_dir()
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "windows_startup_launchers.json"

    def install_runtime_launcher(self, *, name: str | None = None, public: bool = False) -> dict[str, Any]:
        launcher_name = name or self.settings.service_task_name
        script_path = self.settings.root_dir / "scripts" / "run_runtime_service.ps1"
        argument_suffix = " -Public" if public else ""
        content = (
            "@echo off\n"
            "setlocal\n"
            f'cd /d "{self.settings.root_dir}"\n'
            f'start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{script_path}"{argument_suffix}\n'
            "endlocal\n"
        )
        return self._write_launcher(launcher_name, content, command_type="runtime_supervisor")

    def install_recovery_launcher(self, *, name: str | None = None) -> dict[str, Any]:
        launcher_name = name or self.settings.service_recovery_task_name
        script_path = self.settings.root_dir / "scripts" / "runtime_recovery_check.ps1"
        content = (
            "@echo off\n"
            "setlocal\n"
            f'cd /d "{self.settings.root_dir}"\n'
            f'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "{script_path}" -StartIfNeeded -Reason startup_recovery\n'
            "endlocal\n"
        )
        return self._write_launcher(launcher_name, content, command_type="runtime_recovery")

    def remove_launcher(self, *, name: str) -> dict[str, Any]:
        launcher_path = self._launcher_path(name)
        existed = launcher_path.exists()
        removal_mode = "missing"
        if existed:
            try:
                self._delete_launcher(launcher_path)
                removal_mode = "deleted"
            except PermissionError:
                self._write_disabled_stub(launcher_path, name=name)
                removal_mode = "disabled_stub"
        payload = self._snapshot(name=name, command_type="removed")
        payload["removal_mode"] = removal_mode
        status = self.status(names=[self.settings.service_task_name, self.settings.service_recovery_task_name])
        payload["startup_dir"] = status["startup_dir"]
        return payload

    def status(self, *, names: list[str] | None = None) -> dict[str, Any]:
        launcher_names = names or [self.settings.service_task_name, self.settings.service_recovery_task_name]
        items = [self._snapshot(name=item, command_type="status") for item in launcher_names]
        payload = {
            "startup_dir": str(self.startup_dir),
            "items": items,
        }
        self._write_state(payload)
        return payload

    def _write_launcher(self, name: str, content: str, *, command_type: str) -> dict[str, Any]:
        self.startup_dir.mkdir(parents=True, exist_ok=True)
        launcher_path = self._launcher_path(name)
        launcher_path.write_text(content, encoding="utf-8")
        payload = self._snapshot(name=name, command_type=command_type)
        status = self.status(names=[self.settings.service_task_name, self.settings.service_recovery_task_name])
        payload["startup_dir"] = status["startup_dir"]
        return payload

    def _snapshot(self, *, name: str, command_type: str) -> dict[str, Any]:
        launcher_path = self._launcher_path(name)
        preview: str | None = None
        launcher_state = "missing"
        active = False
        if launcher_path.exists():
            content = launcher_path.read_text(encoding="utf-8")
            preview = content.splitlines()[0] if content else ""
            if self.DISABLED_MARKER in content:
                launcher_state = "disabled"
            else:
                launcher_state = "active"
                active = True
        return asdict(
            WindowsStartupLauncher(
                name=name,
                path=str(launcher_path),
                exists=launcher_path.exists(),
                active=active,
                launcher_state=launcher_state,
                command_type=command_type,
                content_preview=preview,
            )
        )

    def _delete_launcher(self, launcher_path: Path) -> None:
        launcher_path.unlink(missing_ok=True)

    def _write_disabled_stub(self, launcher_path: Path, *, name: str) -> None:
        content = (
            "@echo off\n"
            f"{self.DISABLED_MARKER}: {name}\n"
            "exit /b 0\n"
        )
        launcher_path.write_text(content, encoding="utf-8")

    def _launcher_path(self, name: str) -> Path:
        safe_name = "".join("_" if char in '<>:"/\\|?*' else char for char in str(name or "JARVIS Startup"))
        return self.startup_dir / f"{safe_name}.cmd"

    def _write_state(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _default_startup_dir(self) -> Path:
        appdata = os.getenv("APPDATA")
        if appdata:
            return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage per-user Windows Startup launchers for the JARVIS runtime.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    runtime_parser = subparsers.add_parser("install-runtime", help="Install the runtime supervisor launcher.")
    runtime_parser.add_argument("--name", default=None, help="Launcher display name.")
    runtime_parser.add_argument("--public", action="store_true", help="Start the runtime supervisor with -Public.")

    recovery_parser = subparsers.add_parser("install-recovery", help="Install the runtime recovery launcher.")
    recovery_parser.add_argument("--name", default=None, help="Launcher display name.")

    remove_parser = subparsers.add_parser("remove", help="Remove a startup launcher by name.")
    remove_parser.add_argument("--name", required=True, help="Launcher display name.")

    status_parser = subparsers.add_parser("status", help="Inspect startup launcher status.")
    status_parser.add_argument("--name", action="append", default=None, help="Launcher name to inspect.")

    args = parser.parse_args()
    manager = WindowsStartupLauncherManager()

    if args.command == "install-runtime":
        payload = manager.install_runtime_launcher(name=args.name, public=bool(args.public))
    elif args.command == "install-recovery":
        payload = manager.install_recovery_launcher(name=args.name)
    elif args.command == "remove":
        payload = manager.remove_launcher(name=args.name)
    else:
        payload = manager.status(names=args.name)

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
