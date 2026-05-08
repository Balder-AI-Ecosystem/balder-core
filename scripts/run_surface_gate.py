from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.pytest_gate import run_pytest_gate


DEFAULT_PATHS = [
    "tests/office",
    "tests/browser_agent",
    "tests/desktop_control",
    "tests/memory",
    "tests/skills",
]
FULL_EXTRA_PATHS = [
    "tests/connectors",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the small surface gate.")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Include slower or currently less-stable boundary suites such as connectors.",
    )
    args = parser.parse_args(argv)

    paths = [*DEFAULT_PATHS]
    if args.full:
        paths.extend(FULL_EXTRA_PATHS)
    paths.append("-q")
    return run_pytest_gate(paths)


if __name__ == "__main__":
    raise SystemExit(main())
