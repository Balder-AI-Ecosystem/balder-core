from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


PASSING = {"pass", "healthy", "ready"}


@dataclass
class ProductReadinessGate:
    name: str
    status: str
    severity: str
    detail: str
    path: str | None = None


@dataclass
class ProductReadinessResult:
    updated_at: str
    target_mode: str
    overall_status: str
    summary: str
    gates: list[ProductReadinessGate]
    report_path: str


class ProductReadinessRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.path = self.state_dir / "latest_product_readiness.json"

    def run(self, *, target_mode: str = "prod") -> dict[str, Any]:
        target_mode = str(target_mode or "prod").strip().lower()
        gates = self._build_gates(target_mode)
        overall_status = self._rollup(gates)
        summary = self._summary(overall_status, gates)
        report_path = self._write_report(
            target_mode=target_mode,
            overall_status=overall_status,
            summary=summary,
            gates=gates,
        )
        payload = asdict(
            ProductReadinessResult(
                updated_at=datetime.now(timezone.utc).isoformat(),
                target_mode=target_mode,
                overall_status=overall_status,
                summary=summary,
                gates=gates,
                report_path=report_path,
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
                "target_mode": None,
                "overall_status": "unknown",
                "summary": "Product readiness has not been evaluated yet.",
                "gates": [],
                "report_path": None,
                "path": str(self.path),
            }
        payload = self._read_json(self.path) or {}
        payload["path"] = str(self.path)
        return payload

    def _build_gates(self, target_mode: str) -> list[ProductReadinessGate]:
        gates = [
            self._status_gate(
                name="runtime_preflight",
                filename="runtime_preflight.json",
                keys=("operational_status", "overall_status"),
                accepted={"healthy"} if target_mode in {"prod", "rc"} else {"healthy", "degraded"},
                missing_severity="blocker",
            ),
            self._status_gate(
                name="watchdog",
                filename="runtime_watchdog_status.json",
                keys=("status",),
                accepted={"healthy"} if target_mode in {"prod", "rc"} else {"healthy", "degraded", "unknown"},
                missing_severity="warning",
            ),
            self._status_gate(
                name="capability_matrix",
                filename="latest_capability_matrix.json",
                keys=("overall_status",),
                accepted={"pass"},
                missing_severity="blocker",
            ),
            self._status_gate(
                name="transcript_gate",
                filename="latest_transcript_grade.json",
                keys=("overall_status",),
                accepted={"pass"},
                missing_severity="blocker",
                degraded_severity="blocker" if target_mode in {"prod", "rc"} else "warning",
            ),
            self._status_gate(
                name="autonomy_outcome",
                filename="latest_autonomy_outcome_grade.json",
                keys=("overall_status",),
                accepted={"pass"},
                missing_severity="blocker",
            ),
            self._status_gate(
                name="soak_run",
                filename="latest_soak_run.json",
                keys=("overall_status",),
                accepted={"pass"} if target_mode in {"prod", "rc", "beta"} else {"pass", "unknown"},
                missing_severity="blocker" if target_mode in {"prod", "rc", "beta"} else "warning",
            ),
            self._soak_proveout_gate(target_mode),
            self._status_gate(
                name="autonomy_lifecycle",
                filename="latest_autonomy_lifecycle.json",
                keys=("verification_status",),
                accepted={"pass"},
                missing_severity="blocker",
            ),
            self._status_gate(
                name="tool_adapter_registry",
                filename="latest_tool_adapter_registry.json",
                keys=("overall_status",),
                accepted={"pass"},
                missing_severity="blocker" if target_mode in {"prod", "rc"} else "warning",
            ),
            self._status_gate(
                name="office_flow_regression",
                filename="latest_office_flow_regression.json",
                keys=("overall_status",),
                accepted={"pass"},
                missing_severity="blocker" if target_mode in {"prod", "rc", "beta"} else "warning",
                degraded_severity="blocker" if target_mode in {"prod", "rc", "beta"} else "warning",
            ),
            self._status_gate(
                name="desktop_control_flow",
                filename="latest_desktop_control_flow.json",
                keys=("overall_status",),
                accepted={"pass"},
                missing_severity="blocker" if target_mode in {"prod", "rc", "beta"} else "warning",
                degraded_severity="blocker" if target_mode in {"prod", "rc", "beta"} else "warning",
            ),
            self._promotion_gate(target_mode),
            self._canary_gate(target_mode),
        ]
        return gates

    def _soak_proveout_gate(self, target_mode: str) -> ProductReadinessGate:
        path = self.state_dir / "latest_soak_proveout.json"
        payload = self._read_json(path)
        if payload is None:
            return ProductReadinessGate(
                name="soak_proveout",
                status="missing",
                severity="blocker" if target_mode in {"prod", "rc"} else "warning",
                detail="latest_soak_proveout.json is missing.",
                path=str(path),
            )

        status = str(payload.get("overall_status") or "unknown")
        normalized = status.lower()
        if target_mode in {"prod", "rc"}:
            required_schema = {"gap_ok", "max_gap_hours", "max_observed_gap_hours"}
            missing_schema = sorted(required_schema.difference(payload.keys()))
            if missing_schema:
                return ProductReadinessGate(
                    name="soak_proveout",
                    status="schema_stale",
                    severity="blocker",
                    detail=f"soak_proveout gate is missing prove-out gap fields: {', '.join(missing_schema)}.",
                    path=str(path),
                )
            if normalized == "pass" and payload.get("gap_ok") is True:
                return ProductReadinessGate(
                    name="soak_proveout",
                    status=status,
                    severity="ok",
                    detail="soak_proveout gate is green.",
                    path=str(path),
                )
            return ProductReadinessGate(
                name="soak_proveout",
                status=status,
                severity="blocker",
                detail=f"soak_proveout gate is {status}.",
                path=str(path),
            )

        return self._status_gate(
            name="soak_proveout",
            filename="latest_soak_proveout.json",
            keys=("overall_status",),
            accepted={"pass", "degraded", "unknown"},
            missing_severity="warning",
        )

    def _status_gate(
        self,
        *,
        name: str,
        filename: str,
        keys: tuple[str, ...],
        accepted: set[str],
        missing_severity: str,
        degraded_severity: str = "warning",
    ) -> ProductReadinessGate:
        path = self.state_dir / filename
        payload = self._read_json(path)
        if payload is None:
            return ProductReadinessGate(
                name=name,
                status="missing",
                severity=missing_severity,
                detail=f"{filename} is missing.",
                path=str(path),
            )
        status = "unknown"
        for key in keys:
            if payload.get(key):
                status = str(payload.get(key))
                break
        normalized = status.lower()
        if normalized in accepted:
            severity = "ok"
            detail = f"{name} gate is green."
        elif normalized in {"degraded", "unknown", "missing"}:
            severity = degraded_severity
            detail = f"{name} gate is {status}."
        else:
            severity = "blocker"
            detail = f"{name} gate is {status}."
        return ProductReadinessGate(name=name, status=status, severity=severity, detail=detail, path=str(path))

    def _promotion_gate(self, target_mode: str) -> ProductReadinessGate:
        path = self.state_dir / "latest_promotion_decision.json"
        payload = self._read_json(path)
        if payload is None:
            return ProductReadinessGate(
                name="promotion_decision",
                status="missing",
                severity="warning" if target_mode == "dev" else "blocker",
                detail="latest_promotion_decision.json is missing.",
                path=str(path),
            )
        verdict = str(payload.get("verdict") or "unknown")
        if verdict in {"ready"} or (target_mode in {"dev", "beta", "rc"} and verdict == "canary"):
            severity = "ok"
        elif verdict == "canary":
            severity = "warning"
        else:
            severity = "blocker"
        return ProductReadinessGate(
            name="promotion_decision",
            status=verdict,
            severity=severity,
            detail=str(payload.get("reason") or f"Promotion verdict is {verdict}."),
            path=str(path),
        )

    def _canary_gate(self, target_mode: str) -> ProductReadinessGate:
        path = self.state_dir / "latest_canary_state.json"
        payload = self._read_json(path)
        if payload is None:
            return ProductReadinessGate(
                name="canary_state",
                status="missing",
                severity="warning" if target_mode != "prod" else "blocker",
                detail="latest_canary_state.json is missing.",
                path=str(path),
            )
        status = str(payload.get("status") or "unknown")
        if status in {"idle", "pass"}:
            severity = "ok"
        elif status == "active" and target_mode in {"dev", "beta", "rc"}:
            severity = "warning"
        else:
            severity = "blocker"
        return ProductReadinessGate(
            name="canary_state",
            status=status,
            severity=severity,
            detail=str(payload.get("notes") or f"Canary status is {status}."),
            path=str(path),
        )

    def _rollup(self, gates: list[ProductReadinessGate]) -> str:
        if any(gate.severity == "blocker" for gate in gates):
            return "blocked"
        if any(gate.severity == "warning" for gate in gates):
            return "degraded"
        return "pass"

    def _summary(self, overall_status: str, gates: list[ProductReadinessGate]) -> str:
        blockers = [gate.name for gate in gates if gate.severity == "blocker"]
        warnings = [gate.name for gate in gates if gate.severity == "warning"]
        if blockers:
            return f"Product readiness is blocked by: {', '.join(blockers)}."
        if warnings:
            return f"Product readiness is degraded by: {', '.join(warnings)}."
        return "All product readiness gates are green."

    def _write_report(
        self,
        *,
        target_mode: str,
        overall_status: str,
        summary: str,
        gates: list[ProductReadinessGate],
    ) -> str:
        path = self.outputs_dir / f"product_readiness_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Product Readiness Gate",
            "",
            f"- Target mode: `{target_mode}`",
            f"- Overall status: `{overall_status}`",
            f"- Summary: {summary}",
            "",
            "## Gates",
            "",
        ]
        for gate in gates:
            lines.extend(
                [
                    f"### {gate.name}",
                    "",
                    f"- Status: `{gate.status}`",
                    f"- Severity: `{gate.severity}`",
                    f"- Detail: {gate.detail}",
                    f"- Path: `{gate.path or 'n/a'}`",
                    "",
                ]
            )
        path.write_text("\n".join(lines), encoding="utf-8")
        return str(path)

    def _read_json(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}
