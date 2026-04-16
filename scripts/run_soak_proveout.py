from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ecosystem.evals import SoakProveOutRunner


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate whether recent soak campaigns satisfy long-running prove-out requirements.")
    parser.add_argument("--required-campaigns", type=int, default=None, help="Minimum recent campaigns required.")
    parser.add_argument("--required-hours", type=float, default=None, help="Minimum wall-clock coverage required.")
    parser.add_argument("--freshness-hours", type=int, default=None, help="How fresh the latest campaign must be.")
    parser.add_argument("--max-non-pass-campaigns", type=int, default=None, help="Allowed non-pass campaigns in the prove-out window.")
    args = parser.parse_args()

    payload = SoakProveOutRunner().run(
        required_campaigns=args.required_campaigns,
        required_hours=args.required_hours,
        freshness_hours=args.freshness_hours,
        max_non_pass_campaigns=args.max_non_pass_campaigns,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
