from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run_pytest_gate(paths: list[str], *, extra_args: list[str] | None = None) -> int:
    command = [sys.executable, "-m", "pytest", *paths]
    if extra_args:
        command.extend(extra_args)
    completed = subprocess.run(command, cwd=ROOT)
    return int(completed.returncode)
