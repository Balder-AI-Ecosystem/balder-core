from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.pytest_gate import run_pytest_gate


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the fast architecture gate.")
    parser.add_argument(
        "--collect-only",
        action="store_true",
        help="Collect tests for the full tree after the architecture gate passes.",
    )
    args = parser.parse_args(argv)

    code = run_pytest_gate(["tests/architecture", "-q"])
    if code != 0 or not args.collect_only:
        return code
    return run_pytest_gate(["tests", "--collect-only", "-q"])


if __name__ == "__main__":
    raise SystemExit(main())
