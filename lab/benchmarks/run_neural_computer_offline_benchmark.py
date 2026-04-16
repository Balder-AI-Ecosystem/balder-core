from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.evals import NeuralComputerOfflineBenchmarkRunner


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the offline Neural Computer benchmark.")
    parser.add_argument("--model", default="", help="Override the planner/reasoning model.")
    parser.add_argument(
        "--tier",
        default="signal_discovery_tier",
        help="Label for model tier provenance, e.g. signal_discovery_tier or robustness_confirmation_tier.",
    )
    parser.add_argument(
        "--case-id",
        action="append",
        default=[],
        help="Optional case id filter. Can be passed multiple times.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=int,
        default=90,
        help="Per-request timeout for model generations.",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    payload = NeuralComputerOfflineBenchmarkRunner(
        model=args.model or None,
        model_tier=str(args.tier or "signal_discovery_tier"),
        case_ids=list(args.case_id or []),
        request_timeout_seconds=int(args.timeout_seconds or 90),
    ).run()
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0 if payload["overall_status"] in {"pass", "degraded"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
