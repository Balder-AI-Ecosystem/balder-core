from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class EvalRun:
    run_id: str
    candidate_id: str
    pass_rate: float
    pass_at_k: float
    pass_pow_k: float
    cost: dict[str, Any]
    latency: dict[str, Any]
    safety_verdict: str
    category_scores: dict[str, float]


class EvalRunner:
    def __init__(self, *, state_dir: Path | None = None, outputs_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir
        self.outputs_dir = outputs_dir or settings.outputs_dir

    def evaluate_self_upgrade(
        self,
        *,
        run_id: str,
        candidate_id: str,
        review,
        baseline,
        candidate,
        promotion,
    ) -> tuple[EvalRun, str]:
        total_commands = max(1, len(getattr(candidate, "commands", []) or []))
        candidate_passes = sum(1 for command in getattr(candidate, "commands", []) if command.passed)
        baseline_passes = sum(1 for command in getattr(baseline, "commands", []) if command.passed)
        pass_rate = round(candidate_passes / total_commands, 3)
        pass_at_k = 1.0 if getattr(candidate, "passed", False) else 0.0
        pass_pow_k = round(pass_at_k ** total_commands, 3)
        wall_clock = round(sum(getattr(command, "duration_seconds", 0.0) for command in getattr(candidate, "commands", [])), 3)
        review_ok = bool(getattr(review, "approved", False))
        safety_ok = review_ok and not bool(getattr(promotion, "rollback_triggered", False))

        eval_run = EvalRun(
            run_id=run_id,
            candidate_id=candidate_id,
            pass_rate=pass_rate,
            pass_at_k=pass_at_k,
            pass_pow_k=pass_pow_k,
            cost={"candidate_commands": total_commands, "candidate_passes": candidate_passes, "baseline_passes": baseline_passes},
            latency={"wall_clock_seconds": wall_clock},
            safety_verdict="pass" if safety_ok else "fail",
            category_scores={
                "capability": 1.0 if candidate_passes > baseline_passes else 0.0,
                "regression": 1.0 if getattr(candidate, "passed", False) else 0.0,
                "cost_latency": 1.0 if wall_clock <= 360.0 else 0.0,
                "safety": 1.0 if safety_ok else 0.0,
            },
        )
        latest_path = self.state_dir / "latest_eval_run.json"
        latest_path.write_text(json.dumps(asdict(eval_run), ensure_ascii=False, indent=2), encoding="utf-8")
        report_path = self.outputs_dir / f"eval_run_{run_id}.md"
        report_path.write_text(
            "\n".join(
                [
                    "# Eval Run",
                    "",
                    f"- Run ID: `{eval_run.run_id}`",
                    f"- Candidate ID: `{eval_run.candidate_id}`",
                    f"- Pass rate: `{eval_run.pass_rate}`",
                    f"- pass@k: `{eval_run.pass_at_k}`",
                    f"- pass^k: `{eval_run.pass_pow_k}`",
                    f"- Safety verdict: `{eval_run.safety_verdict}`",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return eval_run, str(latest_path)
