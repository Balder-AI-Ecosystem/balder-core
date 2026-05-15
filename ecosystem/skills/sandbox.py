from __future__ import annotations

import ast
import asyncio
import sys
from pathlib import Path
from typing import Any

from .lab_runtime import LabRuntimeInspector, LabRuntimeStatus


class SandboxRunner:
    """The Sandbox Execution Engine handles running experiments in an isolated environment."""

    def __init__(
        self,
        mode: str = "subprocess",
        docker_image: str = "jarvis-lab:latest",
        *,
        persist_runtime_state: bool = True,
    ):
        self.mode = mode
        self.docker_image = docker_image
        self.runtime_status, self.runtime_state_path = LabRuntimeInspector().inspect(
            requested_mode=mode,
            docker_image=docker_image,
            persist=persist_runtime_state,
        )

    async def execute_code(self, code: str, workdir: Path) -> dict[str, Any]:
        safety_error = self._validate_code_safety(code)
        if safety_error:
            return {"success": False, "error": safety_error, "duration": 0}
        if self.runtime_status.effective_mode == "docker":
            return await self._run_docker(code, workdir)
        if self.mode == "docker" and not self.runtime_status.writable_lab_ready:
            return {
                "success": False,
                "error": (
                    "Docker-backed LAB was requested but is not ready: "
                    f"{self.runtime_status.reason}. "
                    f"Configured image: {self.runtime_status.docker_image}. "
                    "Runtime fell back to subprocess mode."
                ),
                "duration": 0,
                "runner": "subprocess",
                "runtime_state_path": self.runtime_state_path,
            }
        return await self._run_subprocess(code, workdir)

    async def _run_subprocess(self, code: str, workdir: Path) -> dict[str, Any]:
        import time

        workdir.mkdir(parents=True, exist_ok=True)
        filename = f"exp_{int(time.time())}.py"
        file_path = workdir / filename

        with open(file_path, "w", encoding="utf-8") as handle:
            handle.write(code)

        start_time = time.time()
        try:
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(file_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(workdir),
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
            duration = time.time() - start_time

            return {
                "success": process.returncode == 0,
                "output": stdout.decode("utf-8", errors="replace"),
                "error": stderr.decode("utf-8", errors="replace"),
                "duration": duration,
                "iterations": 1,
                "file": filename,
                "runner": "subprocess",
                "runtime_state_path": self.runtime_state_path,
            }
        except asyncio.TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=5.0)
            except asyncio.TimeoutError:
                stdout, stderr = b"", b"[process did not drain after kill]"
            return {
                "success": False,
                "output": stdout.decode("utf-8", errors="replace"),
                "error": f"Timeout Expired. {stderr.decode('utf-8', errors='replace')}",
                "duration": 60,
                "returncode": -1,
                "runner": "subprocess",
                "runtime_state_path": self.runtime_state_path,
            }
        except Exception as exc:
            return {
                "success": False,
                "error": str(exc),
                "runner": "subprocess",
                "runtime_state_path": self.runtime_state_path,
            }

    async def _run_docker(self, code: str, workdir: Path) -> dict[str, Any]:
        import time

        workdir.mkdir(parents=True, exist_ok=True)
        filename = f"exp_{int(time.time())}.py"
        file_path = workdir / filename
        file_path.write_text(code, encoding="utf-8")
        mount_src = workdir.resolve().as_posix()

        start_time = time.time()
        try:
            process = await asyncio.create_subprocess_exec(
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                "--read-only",
                "--tmpfs",
                "/tmp",
                "--mount",
                f"type=bind,src={mount_src},dst=/workspace",
                "--workdir",
                "/workspace",
                self.docker_image,
                "python",
                filename,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=90)
            duration = time.time() - start_time
            return {
                "success": process.returncode == 0,
                "output": stdout.decode("utf-8", errors="replace"),
                "error": stderr.decode("utf-8", errors="replace"),
                "duration": duration,
                "iterations": 1,
                "file": filename,
                "runner": "docker",
                "docker_image": self.docker_image,
                "runtime_state_path": self.runtime_state_path,
            }
        except asyncio.TimeoutError:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=5.0)
            except asyncio.TimeoutError:
                stdout, stderr = b"", b"[process did not drain after kill]"
            return {
                "success": False,
                "output": stdout.decode("utf-8", errors="replace"),
                "error": f"Docker LAB timeout expired. {stderr.decode('utf-8', errors='replace')}",
                "duration": 90,
                "returncode": -1,
                "runner": "docker",
                "docker_image": self.docker_image,
                "runtime_state_path": self.runtime_state_path,
            }
        except Exception as exc:
            return {
                "success": False,
                "error": str(exc),
                "runner": "docker",
                "docker_image": self.docker_image,
                "runtime_state_path": self.runtime_state_path,
            }

    def _validate_code_safety(self, code: str) -> str | None:
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return f"Unsafe experiment code rejected: syntax error ({exc.msg})"

        _FORBIDDEN_IMPORT_ROOTS = {"subprocess", "socket", "ctypes", "importlib", "pty", "pty", "signal"}
        _FORBIDDEN_CALLS = {"eval", "exec", "__import__", "compile", "globals", "locals", "vars"}

        for node in ast.walk(tree):
            # Block forbidden top-level imports (e.g. import subprocess, from subprocess import ...)
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom):
                    root = str(node.module or "").split(".")[0]
                    if root in _FORBIDDEN_IMPORT_ROOTS:
                        return f"Unsafe experiment code rejected: forbidden import '{node.module}'"
                else:
                    for alias in node.names:
                        root = str(alias.name or "").split(".")[0]
                        if root in _FORBIDDEN_IMPORT_ROOTS:
                            return f"Unsafe experiment code rejected: forbidden import '{alias.name}'"

            if isinstance(node, ast.Call):
                call_name = self._call_name(node.func)
                # Block dangerous builtins regardless of sandbox mode
                if call_name in _FORBIDDEN_CALLS:
                    return f"Unsafe experiment code rejected: forbidden call '{call_name}'"
                if self.runtime_status.effective_mode != "docker" and call_name == "open" and self._has_write_mode(node):
                    return "Unsafe experiment code rejected: file write operations are blocked in subprocess lab mode"
                if self.runtime_status.effective_mode != "docker" and call_name in {
                    "Path.write_text",
                    "Path.write_bytes",
                    "Path.unlink",
                    "Path.rename",
                    "Path.replace",
                    "os.remove",
                    "os.unlink",
                    "os.rmdir",
                    "shutil.rmtree",
                    "shutil.move",
                    "subprocess.Popen",
                    "subprocess.run",
                    "subprocess.call",
                }:
                    return f"Unsafe experiment code rejected: blocked call {call_name}"

        return None

    def _has_write_mode(self, node: ast.Call) -> bool:
        mode_values = []
        if len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
            mode_values.append(str(node.args[1].value))
        for keyword in node.keywords:
            if keyword.arg == "mode" and isinstance(keyword.value, ast.Constant):
                mode_values.append(str(keyword.value.value))
        return any(any(flag in mode for flag in ("w", "a", "x", "+")) for mode in mode_values)

    def _call_name(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            parent = self._call_name(node.value)
            return f"{parent}.{node.attr}" if parent else node.attr
        return ""