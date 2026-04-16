from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.runtime.autonomy_lifecycle import read_latest_lifecycle_status


@dataclass
class PromotionDecision:
    decision_id: str
    candidate_id: str
    verdict: str
    reason: str
    rollback_required: bool
    rollback_tier: str
    canary_required: bool
    canary_state_path: str | None = None


@dataclass
class CanaryState:
    updated_at: str
    decision_id: str | None
    candidate_id: str | None
    status: str
    risk_level: str
    rollback_tier: str
    observation_runs_required: int
    observation_runs_completed: int
    notes: str


class PromotionGate:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir
        self.canary_path = self.state_dir / "latest_canary_state.json"

    def decide(
        self,
        *,
        run_id: str,
        candidate_id: str,
        eval_run,
        allow_promotion: bool,
        promotion,
    ) -> tuple[PromotionDecision, str]:
        rollback_tier = "none"
        canary_required = False
        canary_state_path: str | None = None
        capability_gate = self._read_gate_status("latest_capability_matrix.json", default="unknown")
        transcript_gate = self._read_gate_status("latest_transcript_grade.json", default="unknown")
        soak_gate = self._read_gate_status("latest_soak_run.json", default="unknown")
        soak_proveout_gate = self._read_gate_status("latest_soak_proveout.json", default="missing")
        autonomy_outcome_gate = self._read_gate_status("latest_autonomy_outcome_grade.json", default="unknown")
        lifecycle_gate = read_latest_lifecycle_status(self.state_dir)
        candidate_id_text = str(candidate_id or "")
        if not allow_promotion:
            verdict = "defer"
            reason = "Promotion was disabled for this run."
        elif capability_gate != "pass":
            verdict = "defer"
            reason = f"Capability gate is not green (`{capability_gate}`)."
            rollback_tier = "state_only"
        elif transcript_gate != "pass":
            verdict = "defer"
            reason = f"Transcript gate is not green (`{transcript_gate}`)."
            rollback_tier = "state_only"
        elif soak_gate != "pass":
            verdict = "defer"
            reason = f"Soak gate is not green (`{soak_gate}`)."
            rollback_tier = "state_only"
        elif soak_proveout_gate not in {"pass", "missing"}:
            verdict = "defer"
            reason = f"Soak prove-out gate is not green (`{soak_proveout_gate}`)."
            rollback_tier = "state_only"
        elif autonomy_outcome_gate != "pass":
            verdict = "defer"
            reason = f"Autonomy outcome gate is not green (`{autonomy_outcome_gate}`)."
            rollback_tier = "state_only"
        elif lifecycle_gate not in {"pass", "missing"}:
            verdict = "defer"
            reason = f"Autonomy lifecycle verification is not green (`{lifecycle_gate}`)."
            rollback_tier = "state_only"
        elif eval_run is None and candidate_id_text.startswith("scenario:"):
            verdict = "defer"
            reason = "Promotion candidate is missing an evaluation run."
            rollback_tier = "state_only"
        elif eval_run is None:
            verdict = "ready"
            reason = "Promotion gates are green, and the system is waiting for a promotable self-upgrade candidate."
        elif eval_run is not None and not self._eval_categories_green(eval_run):
            verdict = "defer"
            reason = "Evaluation category gates are not all green."
            rollback_tier = "state_only"
        elif getattr(promotion, "success", False) and getattr(eval_run, "safety_verdict", "fail") == "pass":
            verdict = "canary"
            canary_required = True
            risk_level, rollback_tier = self._assess_risk(eval_run)
            canary_state = self._write_canary_state(
                decision_id=f"decision-{run_id}",
                candidate_id=candidate_id,
                risk_level=risk_level,
                rollback_tier=rollback_tier,
            notes="Candidate passed initial gates and entered canary observation before full promotion.",
            )
            canary_state_path = str(self.canary_path)
            reason = (
                "Candidate passed capability, transcript, autonomy outcome, soak, regression, and safety gates, "
                "and was routed into canary observation before full promotion."
            )
        elif getattr(eval_run, "category_scores", {}).get("safety", 0.0) < 1.0:
            verdict = "reject"
            reason = "Candidate failed the safety gate."
            rollback_tier = "workspace"
        else:
            verdict = "defer"
            reason = "Candidate did not clear all promotion criteria."
            rollback_tier = "state_only"

        if verdict != "canary":
            self._write_canary_state(
                decision_id=None,
                candidate_id=None,
                risk_level="none",
                rollback_tier="none",
                notes=f"No active canary. Latest verdict: {verdict}.",
                status="idle",
                observation_runs_completed=0,
            )

        decision = PromotionDecision(
            decision_id=f"decision-{run_id}",
            candidate_id=candidate_id,
            verdict=verdict,
            reason=reason,
            rollback_required=bool(getattr(promotion, "rollback_triggered", False)) or verdict in {"reject", "defer"},
            rollback_tier=rollback_tier,
            canary_required=canary_required,
            canary_state_path=canary_state_path,
        )
        path = self.state_dir / "latest_promotion_decision.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(decision), ensure_ascii=False, indent=2), encoding="utf-8")
        report_path = self.outputs_dir / f"promotion_decision_{run_id}.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            "\n".join(
                [
                    "# Promotion Decision",
                    "",
                    f"- Decision ID: `{decision.decision_id}`",
                    f"- Candidate ID: `{decision.candidate_id}`",
                    f"- Verdict: `{decision.verdict}`",
                    f"- Rollback required: `{decision.rollback_required}`",
                    f"- Rollback tier: `{decision.rollback_tier}`",
                    f"- Canary required: `{decision.canary_required}`",
                    f"- Canary state path: `{decision.canary_state_path or 'n/a'}`",
                    f"- Reason: {decision.reason}",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return decision, str(path)

    def _read_gate_status(self, filename: str, *, default: str) -> str:
        path = self.state_dir / filename
        if not path.exists():
            return default
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return default
        return str(payload.get("overall_status") or default)

    def snapshot_canary(self) -> dict[str, Any]:
        if not self.canary_path.exists():
            return {
                "updated_at": None,
                "decision_id": None,
                "candidate_id": None,
                "status": "idle",
                "risk_level": "none",
                "rollback_tier": "none",
                "observation_runs_required": self.settings.promotion_canary_observation_runs,
                "observation_runs_completed": 0,
                "notes": "No active canary.",
                "path": str(self.canary_path),
            }
        try:
            payload = json.loads(self.canary_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {
                "updated_at": None,
                "decision_id": None,
                "candidate_id": None,
                "status": "unknown",
                "risk_level": "unknown",
                "rollback_tier": "unknown",
                "observation_runs_required": self.settings.promotion_canary_observation_runs,
                "observation_runs_completed": 0,
                "notes": "Failed to read canary state.",
            }
        payload["path"] = str(self.canary_path)
        return payload

    def _assess_risk(self, eval_run) -> tuple[str, str]:
        candidate_commands = int(getattr(eval_run, "cost", {}).get("candidate_commands", 0) or 0)
        pass_rate = float(getattr(eval_run, "pass_rate", 0.0) or 0.0)
        cost_latency = float(getattr(eval_run, "category_scores", {}).get("cost_latency", 0.0) or 0.0)
        capability = float(getattr(eval_run, "category_scores", {}).get("capability", 0.0) or 0.0)
        if candidate_commands >= 6 or pass_rate < 1.0 or cost_latency < 1.0:
            return "high", "workspace"
        if candidate_commands >= 3 or capability < 1.0:
            return "medium", "repo_snapshot"
        return "low", "state_only"

    def _eval_categories_green(self, eval_run) -> bool:
        category_scores = getattr(eval_run, "category_scores", {}) or {}
        required_categories = ("capability", "regression", "cost_latency", "safety")
        return all(float(category_scores.get(category, 0.0) or 0.0) >= 1.0 for category in required_categories)

    def _write_canary_state(
        self,
        *,
        decision_id: str | None,
        candidate_id: str | None,
        risk_level: str,
        rollback_tier: str,
        notes: str,
        status: str = "active",
        observation_runs_completed: int = 0,
    ) -> dict[str, Any]:
        payload = asdict(
            CanaryState(
                updated_at=datetime.now(timezone.utc).isoformat(),
                decision_id=decision_id,
                candidate_id=candidate_id,
                status=status,
                risk_level=risk_level,
                rollback_tier=rollback_tier,
                observation_runs_required=self.settings.promotion_canary_observation_runs,
                observation_runs_completed=observation_runs_completed,
                notes=notes,
            )
        )
        self.canary_path.parent.mkdir(parents=True, exist_ok=True)
        self.canary_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload
