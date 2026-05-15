from __future__ import annotations

import json

from ecosystem.domains.memory.migration import ExternalBrainMigrationManager


def main() -> int:
    payload = ExternalBrainMigrationManager().migrate()
    print(
        json.dumps(
            {
                "manifest_path": payload.manifest_path,
                "archive_manifest_path": payload.archive_manifest_path,
                "migrated_count": payload.migrated_count,
                "skipped_count": payload.skipped_count,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
