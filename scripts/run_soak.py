from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ecosystem.evals import SoakRunner


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a short JARVIS runtime soak check.")
    parser.add_argument("--probes", type=int, default=None, help="Number of probe turns to run.")
    parser.add_argument("--interval", type=float, default=None, help="Seconds between probe turns.")
    args = parser.parse_args()

    result = SoakRunner().run(probe_count=args.probes, interval_seconds=args.interval)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
