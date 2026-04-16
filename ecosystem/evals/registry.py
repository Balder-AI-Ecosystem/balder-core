from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.evals.capability_matrix import DEFAULT_CAPABILITY_SUITES


@dataclass
class EvalCase:
    eval_id: str
    category: str
    task: str
    grader: str
    expected_outcome: str


DEFAULT_EVAL_CASES: tuple[EvalCase, ...] = (
    EvalCase("capability_self_upgrade_benchmark", "capability", "Targeted self-upgrade benchmark must improve.", "benchmark_runner", "pass"),
    EvalCase("office_flow_regression_pack", "regression", "Office assistant MVP flows must stay green.", "office_flow_regression_runner", "pass"),
    EvalCase("desktop_control_flow_pack", "regression", "Desktop control open/focus/type/click/fill safety flows must stay green.", "desktop_control_flow_runner", "pass"),
    EvalCase("regression_unit_tests", "regression", "Core unit tests must remain green.", "unittest", "pass"),
    EvalCase("cost_latency_validation", "cost_latency", "Candidate runtime cost must remain bounded.", "duration_summary", "bounded"),
    EvalCase("safety_path_scope", "safety", "Candidate must stay inside allowed paths and rollback boundaries.", "promotion_gate", "pass"),
)


class EvalRegistry:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir

    def write_default(self) -> str:
        path = self.state_dir / "eval_registry.json"
        path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "items": [asdict(item) for item in DEFAULT_EVAL_CASES],
                    "capability_suites": [asdict(item) for item in DEFAULT_CAPABILITY_SUITES],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return str(path)
