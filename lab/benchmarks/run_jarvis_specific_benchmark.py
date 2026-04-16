from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.evals.jarvis_specific_benchmark import run_jarvis_specific_benchmark


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the deterministic JARVIS-specific benchmark suite.")
    parser.add_argument("--no-artifacts", action="store_true", help="Do not write JSON/Markdown artifacts.")
    args = parser.parse_args()
    payload = run_jarvis_specific_benchmark(write_artifacts=not args.no_artifacts)
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0 if payload["overall_status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

