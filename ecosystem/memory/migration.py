from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.memory.library import ExternalBrainLibrary


@dataclass
class MigrationRecord:
    source_path: str
    target_path: str
    lane: str
    canonical_zone: str
    status: str


@dataclass
class ExternalBrainMigrationResult:
    manifest_path: str
    archive_manifest_path: str
    migrated_count: int
    skipped_count: int


class ExternalBrainMigrationManager:
    def __init__(
        self,
        *,
        external_brain_dir: Path | None = None,
        state_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.external_brain_dir = Path(external_brain_dir or settings.external_brain_dir)
        self.state_dir = Path(state_dir or settings.state_dir)
        self.manifest_path = self.state_dir / "external_brain_migration_manifest.json"
        self.archive_manifest_path = self.state_dir / "external_brain_archive_manifest.json"
        self.library = ExternalBrainLibrary(root=self.external_brain_dir)

    def migrate(self) -> ExternalBrainMigrationResult:
        records: list[MigrationRecord] = []
        archive_items: list[dict[str, Any]] = []
        migrated_count = 0
        skipped_count = 0
        for path in self.library._iter_documents():
            relative = path.relative_to(self.external_brain_dir).as_posix()
            top_level = relative.split("/", 1)[0]
            if top_level in {"world", "self", "procedural", "user", "index", "control"}:
                continue

            full_zone = ".".join(path.relative_to(self.external_brain_dir).parts[:-1]) or self.library._resolve_zone(path)
            canonical_zone = self.library._resolve_canonical_zone(path, zone=full_zone)
            lane = self.library._resolve_lane(path, zone=full_zone)
            destination = self.external_brain_dir / canonical_zone.replace(".", "/") / path.name
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                status = "skipped_existing"
                skipped_count += 1
            else:
                destination.write_bytes(path.read_bytes())
                status = "migrated"
                migrated_count += 1

            records.append(
                MigrationRecord(
                    source_path=str(path),
                    target_path=str(destination),
                    lane=lane,
                    canonical_zone=canonical_zone,
                    status=status,
                )
            )
            archive_items.append(
                {
                    "legacy_path": relative,
                    "canonical_path": destination.relative_to(self.external_brain_dir).as_posix(),
                    "deprecation_after": (datetime.now(timezone.utc) + timedelta(days=30)).date().isoformat(),
                    "status": status,
                }
            )

        manifest_payload = {
            "updated_at": _utc_now(),
            "migrated_count": migrated_count,
            "skipped_count": skipped_count,
            "items": [asdict(item) for item in records],
        }
        archive_payload = {
            "updated_at": _utc_now(),
            "compatibility_window_days": 30,
            "items": archive_items,
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        self.archive_manifest_path.write_text(json.dumps(archive_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return ExternalBrainMigrationResult(
            manifest_path=str(self.manifest_path),
            archive_manifest_path=str(self.archive_manifest_path),
            migrated_count=migrated_count,
            skipped_count=skipped_count,
        )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
