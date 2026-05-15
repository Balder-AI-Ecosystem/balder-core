from __future__ import annotations

import os
import shutil
import tempfile
import uuid
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
PYTEST_TMP_DIR = ROOT_DIR / "runtime" / "tmp" / "pytest"

PYTEST_TMP_DIR.mkdir(parents=True, exist_ok=True)

os.environ["TMP"] = str(PYTEST_TMP_DIR)
os.environ["TEMP"] = str(PYTEST_TMP_DIR)
os.environ["TMPDIR"] = str(PYTEST_TMP_DIR)
tempfile.tempdir = str(PYTEST_TMP_DIR)


def _workspace_mkdtemp(
    suffix: str | None = None,
    prefix: str | None = None,
    dir: str | os.PathLike[str] | None = None,
) -> str:
    base = Path(dir).resolve() if dir else PYTEST_TMP_DIR
    base.mkdir(parents=True, exist_ok=True)
    safe_prefix = str(prefix or "tmp")
    safe_suffix = str(suffix or "")
    for _ in range(100):
        candidate = base / f"{safe_prefix}{uuid.uuid4().hex}{safe_suffix}"
        try:
            candidate.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            continue
        return str(candidate)
    raise FileExistsError(f"could not allocate temporary directory under {base}")


class WorkspaceTemporaryDirectory:
    def __init__(
        self,
        suffix: str | None = None,
        prefix: str | None = None,
        dir: str | os.PathLike[str] | None = None,
        ignore_cleanup_errors: bool = False,
        *,
        delete: bool = True,
    ) -> None:
        self.name = _workspace_mkdtemp(suffix=suffix, prefix=prefix, dir=dir)
        self.ignore_cleanup_errors = bool(ignore_cleanup_errors)
        self.delete = bool(delete)

    def __enter__(self) -> str:
        return self.name

    def __exit__(self, exc_type, exc, tb) -> None:
        self.cleanup()

    def cleanup(self) -> None:
        if self.delete:
            shutil.rmtree(self.name, ignore_errors=self.ignore_cleanup_errors or True)


tempfile.mkdtemp = _workspace_mkdtemp
tempfile.TemporaryDirectory = WorkspaceTemporaryDirectory
