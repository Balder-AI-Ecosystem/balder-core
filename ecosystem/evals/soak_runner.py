from __future__ import annotations

import asyncio
import json
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.evals.transcript_grader import TranscriptGradeRunner
from ecosystem.llm.client import LLMClient
from ecosystem.runtime.preflight import RuntimePreflightManager


DEFAULT_SOAK_MESSAGES: tuple[str, ...] = (
    "xin chao",
    "ban la ai",
    "tom tat trang thai runtime trong 1 cau",
)


@dataclass
class SoakProbeResult:
    probe_index: int
    message: str
    started_at: str
    ended_at: str
    duration_seconds: float
    preflight_status: str
    watchdog_status: str
    server_available: bool
    response_present: bool
    latency_ok: bool
    trace_id: str | None
    trace_status: str | None
    model: str | None
    mode: str | None
    intent: str | None
    verdict: str
    note: str


@dataclass
class SoakRunResult:
    updated_at: str
    overall_status: str
    total_probes: int
    passed_probes: int
    pass_rate: float
    probe_interval_seconds: float
    latency_threshold_seconds: float
    total_duration_seconds: float
    preflight_status: str
    watchdog_status: str
    capability_status: str
    transcript_status: str
    items: list[SoakProbeResult]
    report_path: str


class SoakRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_soak_run.json"
        self.preflight_manager = RuntimePreflightManager(state_dir=self.state_dir)

    def run(
        self,
        *,
        probe_count: int | None = None,
        interval_seconds: float | None = None,
        latency_threshold_seconds: float | None = None,
        messages: tuple[str, ...] = DEFAULT_SOAK_MESSAGES,
    ) -> dict[str, Any]:
        total_probes = max(1, int(probe_count or self.settings.soak_probe_count))
        wait_seconds = max(0.0, float(interval_seconds if interval_seconds is not None else self.settings.soak_probe_interval_seconds))
        latency_threshold = max(
            1.0,
            float(
                latency_threshold_seconds
                if latency_threshold_seconds is not None
                else self.settings.soak_probe_latency_threshold_seconds
            ),
        )
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.outputs_dir.mkdir(parents=True, exist_ok=True)

        started = time.perf_counter()
        items: list[SoakProbeResult] = []
        final_preflight_status = "unknown"
        final_watchdog_status = "unknown"
        service_mode = self._service_mode_available()

        for probe_index in range(total_probes):
            message = messages[probe_index % len(messages)]
            probe_started_at = datetime.now(timezone.utc).isoformat()
            probe_started = time.perf_counter()
            probe_result: dict[str, Any] = {}

            try:
                probe_result = self._run_probe_message(message, service_mode=service_mode)
                note = "probe_ok"
            except Exception as exc:
                note = str(exc).strip() or exc.__class__.__name__

            probe_duration = round(max(0.0, time.perf_counter() - probe_started), 3)
            probe_ended_at = datetime.now(timezone.utc).isoformat()
            preflight = self._runtime_preflight(service_mode=service_mode)
            effective_preflight_status = self._effective_preflight_status(preflight)
            watchdog = self._runtime_watchdog(service_mode=service_mode)
            effective_watchdog_status = self._effective_watchdog_status(watchdog)
            latest_trace = self._latest_chat_trace()
            response = str(probe_result.get("content") or "").strip()
            server_available = self._server_available()
            latency_ok = probe_duration <= latency_threshold
            failure_note = self._failure_note(response=response, trace=latest_trace, fallback=note)
            verdict = self._probe_verdict(
                response=response,
                trace=latest_trace,
                preflight_status=effective_preflight_status,
                watchdog_status=effective_watchdog_status,
                server_available=server_available,
                latency_ok=latency_ok,
            )
            items.append(
                SoakProbeResult(
                    probe_index=probe_index + 1,
                    message=message,
                    started_at=probe_started_at,
                    ended_at=probe_ended_at,
                    duration_seconds=probe_duration,
                    preflight_status=effective_preflight_status,
                    watchdog_status=str(watchdog.get("status") or "unknown"),
                    server_available=server_available,
                    response_present=bool(response),
                    latency_ok=latency_ok,
                    trace_id=latest_trace.get("trace_id"),
                    trace_status=latest_trace.get("status"),
                    model=probe_result.get("model"),
                    mode=probe_result.get("mode"),
                    intent=probe_result.get("intent"),
                    verdict=verdict,
                    note=failure_note,
                )
            )
            final_preflight_status = effective_preflight_status
            final_watchdog_status = effective_watchdog_status
            if probe_index + 1 < total_probes and wait_seconds > 0:
                self._sleep(wait_seconds)

        transcript = TranscriptGradeRunner(state_dir=self.state_dir, outputs_dir=self.outputs_dir).run(
            max_traces=max(8, total_probes)
        )
        capability = self._read_json(
            self.state_dir / "latest_capability_matrix.json",
            {"overall_status": "unknown", "passed_suites": 0, "total_suites": 0},
        )
        passed = sum(1 for item in items if item.verdict == "pass")
        overall_status = self._overall_status(
            pass_rate=(passed / total_probes) if total_probes else 0.0,
            preflight_status=final_preflight_status,
            watchdog_status=final_watchdog_status,
        )
        report_path = self._write_report(
            items=items,
            overall_status=overall_status,
            capability_status=str(capability.get("overall_status") or "unknown"),
            transcript_status=str(transcript.get("overall_status") or "unknown"),
            passed=passed,
            total=total_probes,
            total_duration_seconds=round(max(0.0, time.perf_counter() - started), 3),
        )
        result = SoakRunResult(
            updated_at=datetime.now(timezone.utc).isoformat(),
            overall_status=overall_status,
            total_probes=total_probes,
            passed_probes=passed,
            pass_rate=round((passed / total_probes) if total_probes else 0.0, 3),
            probe_interval_seconds=wait_seconds,
            latency_threshold_seconds=latency_threshold,
            total_duration_seconds=round(max(0.0, time.perf_counter() - started), 3),
            preflight_status=final_preflight_status,
            watchdog_status=final_watchdog_status,
            capability_status=str(capability.get("overall_status") or "unknown"),
            transcript_status=str(transcript.get("overall_status") or "unknown"),
            items=items,
            report_path=report_path,
        )
        payload = asdict(result)
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["path"] = str(self.path)
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.path.exists():
            return {
                "updated_at": None,
                "overall_status": "unknown",
                "total_probes": 0,
                "passed_probes": 0,
                "pass_rate": 0.0,
                "probe_interval_seconds": self.settings.soak_probe_interval_seconds,
                "latency_threshold_seconds": self.settings.soak_probe_latency_threshold_seconds,
                "total_duration_seconds": 0.0,
                "preflight_status": "unknown",
                "watchdog_status": "unknown",
                "capability_status": "unknown",
                "transcript_status": "unknown",
                "items": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload = self._read_json(self.path, {})
        payload["path"] = str(self.path)
        return payload

    def _run_probe_message(self, message: str, *, service_mode: bool) -> dict[str, Any]:
        if service_mode:
            return self._run_probe_via_service(message)
        from ecosystem.runtime.orchestrator import run_turn

        return asyncio.run(run_turn(message))

    def _run_probe_via_service(self, message: str) -> dict[str, Any]:
        payload = json.dumps({"message": message}).encode("utf-8")
        request = urllib.request.Request(
            self._service_url("/chat"),
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))

    def _server_available(self) -> bool:
        client = LLMClient()
        try:
            return bool(client.server_available())
        finally:
            client.close()

    def _sleep(self, interval_seconds: float) -> None:
        time.sleep(interval_seconds)

    def _service_mode_available(self) -> bool:
        try:
            with urllib.request.urlopen(self._service_url("/health"), timeout=5) as response:
                return int(getattr(response, "status", 0) or 0) == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def _runtime_preflight(self, *, service_mode: bool) -> dict[str, Any]:
        if service_mode:
            payload = self._service_json("/runtime/preflight")
            if payload is not None:
                return payload
        return self.preflight_manager.run()

    def _runtime_watchdog(self, *, service_mode: bool) -> dict[str, Any]:
        if service_mode:
            payload = self._service_json("/runtime/watchdog")
            if payload is not None:
                return payload
        return self._read_json(
            self.state_dir / "runtime_watchdog_status.json",
            {"status": "unknown", "message": "Watchdog has not produced a state yet."},
        )

    def _effective_preflight_status(self, preflight: dict[str, Any]) -> str:
        return str(preflight.get("operational_status") or preflight.get("overall_status") or "unknown")

    def _effective_watchdog_status(self, watchdog: dict[str, Any]) -> str:
        raw_status = str(watchdog.get("status") or "unknown")
        if raw_status != "degraded":
            return raw_status
        if not self._is_non_serving_watchdog_degradation(watchdog):
            return raw_status
        return "healthy"

    def _is_non_serving_watchdog_degradation(self, watchdog: dict[str, Any]) -> bool:
        if str(watchdog.get("preflight_status") or "unknown") != "healthy":
            return False
        recovery_action = str(watchdog.get("recovery_action") or "").strip()
        if recovery_action:
            return False
        soak_proveout_status = str(watchdog.get("soak_proveout_status") or "unknown")
        queue_saturation = bool(watchdog.get("queue_saturation"))
        stale_source_count = int(watchdog.get("stale_source_count") or 0)
        reports_overdue = bool(watchdog.get("daily_overdue")) or bool(watchdog.get("weekly_overdue"))
        return (
            soak_proveout_status in {"degraded", "blocked"}
            or queue_saturation
            or stale_source_count > 0
            or reports_overdue
        )

    def _service_json(self, path: str) -> dict[str, Any] | None:
        try:
            with urllib.request.urlopen(self._service_url(path), timeout=30) as response:
                return json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
            return None

    def _service_url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.settings.service_port}{path}"

    def _latest_chat_trace(self) -> dict[str, Any]:
        payload = self._read_json(self.state_dir / "live_execution_graph.json", {"recent_traces": []})
        traces = [
            item
            for item in payload.get("recent_traces", [])
            if str(item.get("flow_id") or "") == "chat"
            and str(item.get("trace_kind") or "") in {"chat_turn", "request"}
        ]
        traces.sort(key=lambda item: str(item.get("updated_at") or item.get("ended_at") or ""), reverse=True)
        return traces[0] if traces else {}

    def _probe_verdict(
        self,
        *,
        response: str,
        trace: dict[str, Any],
        preflight_status: str,
        watchdog_status: str,
        server_available: bool,
        latency_ok: bool,
    ) -> str:
        if preflight_status == "blocked" or watchdog_status == "blocked":
            return "fail"
        if not server_available or not response:
            return "fail"
        if self._looks_like_runtime_failure(response) or bool(trace.get("root_cause")):
            return "fail"
        if not latency_ok or preflight_status == "degraded" or watchdog_status == "degraded":
            return "warn"
        return "pass"

    def _overall_status(self, *, pass_rate: float, preflight_status: str, watchdog_status: str) -> str:
        if preflight_status == "blocked" or watchdog_status == "blocked":
            return "blocked"
        if pass_rate >= 0.99 and preflight_status == "healthy" and watchdog_status == "healthy":
            return "pass"
        return "degraded"

    def _failure_note(self, *, response: str, trace: dict[str, Any], fallback: str) -> str:
        root = trace.get("root_cause") or {}
        if root:
            dependency = f" / dep={root.get('suspected_dependency')}" if root.get("suspected_dependency") else ""
            error_label = root.get("label") or root.get("node_id") or "trace_failed"
            error_detail = root.get("error_type") or root.get("error_message") or fallback
            return f"{error_label}: {error_detail}{dependency}"
        if self._looks_like_runtime_failure(response):
            return "runtime_failure_response"
        return fallback

    def _looks_like_runtime_failure(self, response: str) -> bool:
        lowered = str(response or "").lower()
        return "local model request failed" in lowered or "chua nhan duoc phan hoi on dinh" in lowered

    def _write_report(
        self,
        *,
        items: list[SoakProbeResult],
        overall_status: str,
        capability_status: str,
        transcript_status: str,
        passed: int,
        total: int,
        total_duration_seconds: float,
    ) -> str:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = self.outputs_dir / f"soak_run_{run_id}.md"
        lines = [
            "# Soak Run",
            "",
            f"- Overall status: `{overall_status}`",
            f"- Passed probes: `{passed}/{total}`",
            f"- Total duration: `{total_duration_seconds}` seconds",
            f"- Capability status: `{capability_status}`",
            f"- Transcript status: `{transcript_status}`",
            "",
        ]
        for item in items:
            lines.extend(
                [
                    f"## Probe {item.probe_index}",
                    "",
                    f"- Verdict: `{item.verdict}`",
                    f"- Message: `{item.message}`",
                    f"- Duration: `{item.duration_seconds}` seconds",
                    f"- Preflight: `{item.preflight_status}`",
                    f"- Watchdog: `{item.watchdog_status}`",
                    f"- Trace: `{item.trace_id or 'n/a'}` / `{item.trace_status or 'unknown'}`",
                    f"- Note: `{item.note}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _read_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return default
