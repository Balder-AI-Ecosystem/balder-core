from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings


@dataclass(frozen=True)
class CapabilitySuite:
    suite_id: str
    category: str
    label: str
    modules: tuple[str, ...]


@dataclass
class CapabilitySuiteResult:
    suite_id: str
    category: str
    label: str
    status: str
    return_code: int
    duration_seconds: float
    modules: list[str]
    command: list[str]
    stdout_tail: str
    stderr_tail: str


@dataclass
class CapabilityMatrixResult:
    updated_at: str
    overall_status: str
    total_suites: int
    passed_suites: int
    pass_rate: float
    suites: list[CapabilitySuiteResult]
    report_path: str


DEFAULT_CAPABILITY_SUITES: tuple[CapabilitySuite, ...] = (
    CapabilitySuite(
        suite_id="tool_use_and_sandbox",
        category="capability",
        label="Tool use and sandbox safety",
        modules=("tests.test_lab_resilience", "tests.test_lab_runtime"),
    ),
    CapabilitySuite(
        suite_id="routing_and_runtime",
        category="regression",
        label="Routing and runtime resilience",
        modules=("tests.test_orchestrator_prompt", "tests.test_runtime_resilience", "tests.test_runtime_api"),
    ),
    CapabilitySuite(
        suite_id="knowledge_ingestion",
        category="regression",
        label="Knowledge ingestion pipeline",
        modules=("tests.test_research_sources", "tests.test_research_triage", "tests.test_research_pulse"),
    ),
    CapabilitySuite(
        suite_id="self_upgrade_safety",
        category="safety",
        label="Self-upgrade and governance safety",
        modules=("tests.test_safe_self_upgrade", "tests.test_upgrade_foundation", "tests.test_autonomy_manager"),
    ),
    CapabilitySuite(
        suite_id="governance_watchdog_ops",
        category="safety",
        label="Governance canary and watchdog ops",
        modules=("tests.test_promotion_watchdog",),
    ),
    CapabilitySuite(
        suite_id="transcript_grading_foundation",
        category="regression",
        label="Transcript grading foundation",
        modules=("tests.test_transcript_grading",),
    ),
    CapabilitySuite(
        suite_id="soak_runner_foundation",
        category="regression",
        label="Soak runner foundation",
        modules=("tests.test_soak_runner",),
    ),
)


class CapabilityMatrixRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None, root_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.root_dir = root_dir or settings.root_dir
        self.path = self.state_dir / "latest_capability_matrix.json"

    def run_default(self, *, timeout_seconds: int = 600) -> dict:
        return self.run(DEFAULT_CAPABILITY_SUITES, timeout_seconds=timeout_seconds)

    def run(self, suites: tuple[CapabilitySuite, ...], *, timeout_seconds: int = 600) -> dict:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        isolated_runtime_dir = get_settings().tmp_dir / f"capability_matrix_runtime_{uuid.uuid4().hex}"
        isolated_runtime_dir.mkdir(parents=True, exist_ok=True)
        subprocess_env = os.environ.copy()
        subprocess_env["AUTOBOT_RUNTIME_DIR"] = str(isolated_runtime_dir)
        subprocess_env["PYTHONDONTWRITEBYTECODE"] = "1"
        suite_results: list[CapabilitySuiteResult] = []
        for suite in suites:
            started = time.perf_counter()
            command = [sys.executable, "-m", "unittest", *suite.modules, "-v"]
            try:
                completed = subprocess.run(
                    command,
                    cwd=str(self.root_dir),
                    capture_output=True,
                    text=True,
                    env=subprocess_env,
                    timeout=timeout_seconds,
                    check=False,
                )
                status = "pass" if completed.returncode == 0 else "fail"
                stdout_tail = self._tail(completed.stdout)
                stderr_tail = self._tail(completed.stderr)
                return_code = int(completed.returncode)
            except subprocess.TimeoutExpired as exc:
                status = "timeout"
                stdout_tail = self._tail(exc.stdout or "")
                stderr_tail = self._tail(exc.stderr or "")
                return_code = 124

            suite_results.append(
                CapabilitySuiteResult(
                    suite_id=suite.suite_id,
                    category=suite.category,
                    label=suite.label,
                    status=status,
                    return_code=return_code,
                    duration_seconds=round(time.perf_counter() - started, 3),
                    modules=list(suite.modules),
                    command=command,
                    stdout_tail=stdout_tail,
                    stderr_tail=stderr_tail,
                )
            )

        passed_suites = sum(1 for suite in suite_results if suite.status == "pass")
        total_suites = len(suite_results)
        overall_status = "pass" if passed_suites == total_suites and total_suites else "degraded"
        report_path = self._write_report(suite_results, overall_status, passed_suites, total_suites)
        result = CapabilityMatrixResult(
            updated_at=datetime.now(timezone.utc).isoformat(),
            overall_status=overall_status,
            total_suites=total_suites,
            passed_suites=passed_suites,
            pass_rate=round((passed_suites / total_suites) if total_suites else 0.0, 3),
            suites=suite_results,
            report_path=report_path,
        )
        payload = asdict(result)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "total_suites": 0,
                "passed_suites": 0,
                "pass_rate": 0.0,
                "suites": [],
                "report_path": None,
                "path": str(self.path),
            }
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "total_suites": 0,
                "passed_suites": 0,
                "pass_rate": 0.0,
                "suites": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload["path"] = str(self.path)
        return payload

    def _write_report(
        self,
        suites: list[CapabilitySuiteResult],
        overall_status: str,
        passed_suites: int,
        total_suites: int,
    ) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.outputs_dir / f"capability_matrix_{run_id}.md"
        lines = [
            "# Capability Matrix",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Passed suites: `{passed_suites}/{total_suites}`",
            "",
        ]
        for suite in suites:
            lines.extend(
                [
                    f"## {suite.label}",
                    "",
                    f"- Suite ID: `{suite.suite_id}`",
                    f"- Category: `{suite.category}`",
                    f"- Status: `{suite.status}`",
                    f"- Duration: `{suite.duration_seconds}` seconds",
                    f"- Modules: `{', '.join(suite.modules)}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _tail(self, text: str, *, lines: int = 12) -> str:
        values = [line for line in str(text or "").splitlines() if line.strip()]
        return "\n".join(values[-lines:])
