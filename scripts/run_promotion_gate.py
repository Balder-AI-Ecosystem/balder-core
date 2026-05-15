from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.governance_layer.policies import PromotionGate
from scripts.gate_refresh import refresh_promotion_gate_from_artifacts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Refresh promotion and canary readiness from current gate state.")
    parser.add_argument("--run-id", default=None, help="Decision run id. Defaults to the current UTC timestamp.")
    parser.add_argument("--candidate-id", default="none", help="Candidate id to evaluate.")
    parser.add_argument("--disable-promotion", action="store_true", help="Force a deferred decision.")
    parser.add_argument(
        "--runtime-root",
        type=Path,
        default=None,
        help="Refresh the gate from an existing runtime artifact root instead of creating a new decision.",
    )
    args = parser.parse_args(argv)

    if args.runtime_root is not None:
        payload = refresh_promotion_gate_from_artifacts(args.runtime_root)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["verdict"] in {"ready", "canary"} else 1

    run_id = args.run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    gate = PromotionGate()
    decision, decision_path = gate.decide(
        run_id=run_id,
        candidate_id=args.candidate_id,
        eval_run=None,
        allow_promotion=not args.disable_promotion,
        promotion=SimpleNamespace(success=False, rollback_triggered=False),
    )
    payload = {
        "decision": decision.__dict__,
        "decision_path": decision_path,
        "canary": gate.snapshot_canary(),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if decision.verdict in {"ready", "canary"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
