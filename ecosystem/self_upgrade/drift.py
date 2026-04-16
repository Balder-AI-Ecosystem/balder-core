from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


@dataclass
class DriftFinding:
    finding_id: str
    category: str
    severity: str
    message: str
    evidence: dict[str, Any]


class DriftDetector:
    def __init__(self, *, root_dir: Path | None = None, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.root_dir = root_dir or settings.root_dir
        self.state_dir = state_dir or settings.state_dir

    def scan(self, snapshot: dict[str, Any]) -> tuple[list[DriftFinding], str]:
        findings: list[DriftFinding] = []
        docs_text = self._load_docs_text()
        live_paths = [str(path) for path in snapshot.get("runtime_components", []) + snapshot.get("critical_paths", [])]
        for path in live_paths:
            if path and path not in docs_text:
                findings.append(
                    DriftFinding(
                        finding_id=f"doc-missing-{len(findings) + 1}",
                        category="doc_missing_live_component",
                        severity="medium",
                        message=f"Live runtime path '{path}' is missing from the architecture docs.",
                        evidence={"path": path},
                    )
                )

        models_path = self.root_dir / "config" / "models.json"
        try:
            model_cfg = json.loads(models_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            model_cfg = {}
        if not isinstance(model_cfg.get("roles"), dict):
            findings.append(
                DriftFinding(
                    finding_id="missing-role-registry",
                    category="config_drift",
                    severity="high",
                    message="config/models.json does not expose a logical role registry.",
                    evidence={"path": str(models_path)},
                )
            )

        path = self.state_dir / "drift_report.json"
        path.write_text(
            json.dumps(
                {
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "items": [asdict(item) for item in findings],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return findings, str(path)

    def _load_docs_text(self) -> str:
        chunks = []
        for relative in ("docs/ARCHITECTURE.md", "docs/SYSTEM_REALITY_MAP.md"):
            path = self.root_dir / relative
            if path.exists():
                chunks.append(path.read_text(encoding="utf-8", errors="replace"))
        return "\n".join(chunks)
