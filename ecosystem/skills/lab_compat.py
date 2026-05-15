from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import Any
from uuid import uuid4

from .service_dispatch import execute_service_tool_sync
from .lab_runtime import LabRuntimeInspector, LabRuntimeStatus


class LazyObjectProxy:
    def __init__(self, factory):
        self._factory = factory
        self._instance = None

    def _object(self):
        if self._instance is None:
            self._instance = self._factory()
        return self._instance

    def __getattr__(self, name: str):
        return getattr(self._object(), name)


def inspect_lab_runtime(
    *,
    requested_mode: str,
    docker_image: str,
    state_dir: Path | None = None,
    outputs_dir: Path | None = None,
) -> tuple[LabRuntimeStatus, str | None]:
    parameters: dict[str, Any] = {
        "requested_mode": str(requested_mode or "subprocess").strip(),
        "docker_image": str(docker_image or "").strip(),
    }
    if state_dir is not None:
        parameters["state_dir"] = str(state_dir)
    if outputs_dir is not None:
        parameters["outputs_dir"] = str(outputs_dir)
    payload = execute_service_tool_sync(
        tool="lab.runtime_probe",
        input=parameters,
        context={"task_id": f"lab-runtime-probe-{uuid4().hex}"},
    )
    if isinstance(payload, dict) and str(payload.get("effective_mode") or "").strip():
        status = LabRuntimeStatus(
            requested_mode=str(payload.get("requested_mode") or requested_mode or "subprocess"),
            effective_mode=str(payload.get("effective_mode") or "subprocess"),
            docker_image=str(payload.get("docker_image") or docker_image or ""),
            docker_binary_available=bool(payload.get("docker_binary_available", False)),
            docker_daemon_available=bool(payload.get("docker_daemon_available", False)),
            docker_version=str(payload.get("docker_version") or "").strip() or None,
            docker_image_available=bool(payload.get("docker_image_available", False)),
            wsl_backend_available=payload.get("wsl_backend_available"),
            wsl_backend_reason=str(payload.get("wsl_backend_reason") or "").strip() or None,
            writable_lab_ready=bool(payload.get("writable_lab_ready", False)),
            supports_self_mutation=bool(payload.get("supports_self_mutation", False)),
            reason=str(payload.get("reason") or "unknown"),
        )
        return status, str(payload.get("lab_runtime_path") or payload.get("path") or "").strip() or None
    return LabRuntimeInspector(state_dir=state_dir).inspect(
        requested_mode=requested_mode,
        docker_image=docker_image,
    )


def build_sandbox_runner(*, mode: str = "subprocess", docker_image: str = "jarvis-lab:latest"):
    sandbox_module = import_module("ecosystem.skills.sandbox")
    return sandbox_module.SandboxRunner(mode=mode, docker_image=docker_image)


def get_execution_lab_module_class():
    return import_module("ecosystem.skills.execution_lab").ExecutionLabModule


def build_execution_lab_module(
    *,
    state_dir: Path | None = None,
    outputs_dir: Path | None = None,
    tool_manager: Any | None = None,
    lab_runtime_inspector: Any | None = None,
):
    execution_lab_module = get_execution_lab_module_class()
    return execution_lab_module(
        state_dir=state_dir,
        outputs_dir=outputs_dir,
        tool_manager=tool_manager,
        lab_runtime_inspector=lab_runtime_inspector,
    )