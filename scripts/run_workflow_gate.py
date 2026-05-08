from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.pytest_gate import run_pytest_gate


DEFAULT_PATHS = [
    "tests/routing/core",
    "tests/routing/contracts",
    "tests/autonomy",
]
FULL_EXTRA_PATHS = [
    "tests/routing/runtime",
    "tests/runtime",
    "tests/governance",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the small workflow gate.")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include broader runtime and governance workflow suites.",
    )
    args = parser.parse_args(argv)

    paths = [*DEFAULT_PATHS]
    if args.full:
        paths.extend(FULL_EXTRA_PATHS)
    paths.append("-q")
    return run_pytest_gate(paths)


if __name__ == "__main__":
    raise SystemExit(main())
