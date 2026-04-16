from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.evals import ProductReadinessRunner


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate JARVIS product readiness gates.")
    parser.add_argument("--target-mode", default="prod", choices=["dev", "beta", "rc", "prod"])
    args = parser.parse_args()
    payload = ProductReadinessRunner().run(target_mode=args.target_mode)
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0 if payload["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
