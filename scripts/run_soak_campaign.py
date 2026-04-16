from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ecosystem.evals import SoakCampaignRunner


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a multi-round soak campaign for the runtime stack.")
    parser.add_argument("--rounds", type=int, default=None, help="How many soak rounds to run.")
    parser.add_argument("--interval-minutes", type=int, default=None, help="Minutes to wait between rounds.")
    parser.add_argument("--probe-count", type=int, default=None, help="Probe count per round.")
    parser.add_argument(
        "--no-sleep",
        action="store_true",
        help="Skip waiting between rounds. Useful for smoke validation.",
    )
    args = parser.parse_args()

    payload = SoakCampaignRunner().run(
        rounds=args.rounds,
        interval_minutes=args.interval_minutes,
        probe_count=args.probe_count,
        sleep_between_rounds=not args.no_sleep,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
