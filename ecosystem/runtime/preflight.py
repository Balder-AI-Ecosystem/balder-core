from __future__ import annotations

import json
import contextlib
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.execution.lab_runtime import LabRuntimeInspector
from ecosystem.llm.client import LLMClient


@dataclass
class RuntimePreflightCheck:
    name: str
    status: str
    detail: str


@dataclass
class RuntimePreflightReport:
    updated_at: str
    overall_status: str
    operational_status: str
    checks: list[RuntimePreflightCheck]
    model_runtime_available: bool
    chat_runtime_ready: bool
    research_runtime_ready: bool
    docker_requested: bool
    writable_lab_ready: bool
    self_upgrade_lab_ready: bool
    research_source_count: int
    lab_runtime_path: str | None


class RuntimePreflightManager:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.path = self.state_dir / "runtime_preflight.json"

    def run(self) -> dict:
        checks: list[RuntimePreflightCheck] = []
        checks.append(self._check_runtime_paths())
        model_check = self._check_model_runtime()
        checks.append(model_check)
        lab_check, lab_runtime_path, writable_lab_ready = self._check_lab_runtime()
        checks.append(lab_check)
        checks.append(self._check_research_sources())

        overall_status = self._derive_status(checks)
        operational_status = self._derive_operational_status(checks)
        chat_runtime_ready = all(
            check.status == "healthy"
            for check in checks
            if check.name in {"runtime_paths", "model_runtime"}
        )
        research_runtime_ready = chat_runtime_ready
        report = RuntimePreflightReport(
            updated_at=datetime.now(timezone.utc).isoformat(),
            overall_status=overall_status,
            operational_status=operational_status,
            checks=checks,
            model_runtime_available=model_check.status == "healthy",
            chat_runtime_ready=chat_runtime_ready,
            research_runtime_ready=research_runtime_ready,
            docker_requested=self.settings.lab_sandbox_mode == "docker",
            writable_lab_ready=writable_lab_ready,
            self_upgrade_lab_ready=writable_lab_ready and self.settings.lab_sandbox_mode == "docker",
            research_source_count=len(self.settings.research_source_ids),
            lab_runtime_path=lab_runtime_path,
        )
        return self._write(report)

    def _check_runtime_paths(self) -> RuntimePreflightCheck:
        targets = {
            "logs": self.settings.logs_dir,
            "outputs": self.settings.outputs_dir,
            "state": self.settings.state_dir,
            "tmp": self.settings.tmp_dir,
        }
        legacy_probe = self.settings.tmp_dir / ".runtime_preflight_probe"
        try:
            for label, path in targets.items():
                path.mkdir(parents=True, exist_ok=True)
                probe = path / f"runtime_preflight_{label}.probe"
                probe.write_text("ok", encoding="utf-8")
        except OSError as exc:
            return RuntimePreflightCheck(
                name="runtime_paths",
                status="blocked",
                detail=f"Runtime directories are not writable: {exc.filename or exc}",
            )
        with contextlib.suppress(OSError):
            if legacy_probe.exists():
                legacy_probe.unlink(missing_ok=True)
        return RuntimePreflightCheck(
            name="runtime_paths",
            status="healthy",
            detail="Runtime directories are present and writable.",
        )

    def _check_model_runtime(self) -> RuntimePreflightCheck:
        client = LLMClient()
        try:
            if client.server_available():
                return RuntimePreflightCheck(
                    name="model_runtime",
                    status="healthy",
                    detail="Local model runtime is reachable.",
                )
            return RuntimePreflightCheck(
                name="model_runtime",
                status="blocked",
                detail="Local model runtime is unavailable.",
            )
        finally:
            client.close()

    def _check_lab_runtime(self) -> tuple[RuntimePreflightCheck, str | None, bool]:
        runtime, runtime_path = LabRuntimeInspector(state_dir=self.state_dir).inspect(
            requested_mode=self.settings.lab_sandbox_mode,
            docker_image=self.settings.lab_docker_image,
        )
        if self.settings.lab_sandbox_mode == "docker" and not runtime.writable_lab_ready:
            return (
                RuntimePreflightCheck(
                    name="lab_runtime",
                    status="blocked",
                    detail=f"Docker LAB requested but not ready: {runtime.reason}",
                ),
                runtime_path,
                runtime.writable_lab_ready,
            )
        if self.settings.lab_sandbox_mode != "docker":
            return (
                RuntimePreflightCheck(
                    name="lab_runtime",
                    status="degraded",
                    detail=f"LAB is in {runtime.effective_mode} mode; self-mutation stays constrained.",
                ),
                runtime_path,
                runtime.writable_lab_ready,
            )
        return (
            RuntimePreflightCheck(
                name="lab_runtime",
                status="healthy",
                detail=f"Docker LAB ready with image {runtime.docker_image}.",
            ),
            runtime_path,
            runtime.writable_lab_ready,
        )

    def _check_research_sources(self) -> RuntimePreflightCheck:
        if not self.settings.research_source_ids:
            return RuntimePreflightCheck(
                name="research_sources",
                status="degraded",
                detail="No research sources are configured.",
            )
        return RuntimePreflightCheck(
            name="research_sources",
            status="healthy",
            detail=f"{len(self.settings.research_source_ids)} research source(s) configured.",
        )

    def _derive_status(self, checks: list[RuntimePreflightCheck]) -> str:
        blocked_names = {check.name for check in checks if check.status == "blocked"}
        if blocked_names.intersection({"runtime_paths", "model_runtime"}):
            return "blocked"
        if blocked_names:
            return "degraded"
        statuses = {check.status for check in checks}
        if "degraded" in statuses:
            return "degraded"
        return "healthy"

    def _derive_operational_status(self, checks: list[RuntimePreflightCheck]) -> str:
        core_checks = [
            check
            for check in checks
            if check.name in {"runtime_paths", "model_runtime", "research_sources"}
        ]
        blocked_names = {check.name for check in core_checks if check.status == "blocked"}
        if blocked_names.intersection({"runtime_paths", "model_runtime"}):
            return "blocked"
        if any(check.status == "degraded" for check in core_checks):
            return "degraded"
        return "healthy"

    def _write(self, report: RuntimePreflightReport) -> dict:
        payload = asdict(report)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload
