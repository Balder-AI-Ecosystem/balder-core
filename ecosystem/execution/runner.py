import subprocess
from pathlib import Path

from ecosystem.execution.safety import is_command_safe


def run_command(command: str, *, workdir: Path, allow_dangerous: bool = False) -> dict:
    if not allow_dangerous and not is_command_safe(command):
        return {
            "ok": False,
            "stdout": "",
            "stderr": "Blocked by minimal safety gate.",
            "returncode": -1,
        }

    process = subprocess.run(
        command,
        cwd=str(workdir),
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return {
        "ok": process.returncode == 0,
        "stdout": process.stdout.strip(),
        "stderr": process.stderr.strip(),
        "returncode": process.returncode,
    }
