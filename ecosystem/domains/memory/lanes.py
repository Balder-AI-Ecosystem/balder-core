from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


ARTIFACT_BUCKETS = {
    "workflow": "workflows",
    "prompt_pattern": "prompt_patterns",
    "coding_playbook": "coding_playbooks",
    "automation": "automation",
}
LEGACY_PROCEDURAL_MAP = {
    "workflows": "workflows",
    "prompt_templates": "prompt_patterns",
    "reasoning_patterns": "prompt_patterns",
    "coding_skills": "coding_playbooks",
    "automation_scripts": "automation",
}


@dataclass
class LaneWriteResult:
    path: str
    schema_path: str | None = None


class ProceduralBrainManager:
    def __init__(
        self,
        *,
        external_brain_dir: Path | None = None,
        state_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.external_brain_dir = Path(external_brain_dir or settings.external_brain_dir)
        self.state_dir = Path(state_dir or settings.state_dir)
        self.schema_path = self.external_brain_dir / "control" / "ingestion_rules" / "procedural_artifact_schema.json"
        self.manifest_path = self.state_dir / "procedural_brain_manifest.json"

    def write_schema(self) -> str:
        payload = {
            "artifact": "procedural_brain_schema",
            "updated_at": _utc_now(),
            "required_fields": [
                "title",
                "artifact_type",
                "source",
                "captured_at",
                "trust_score",
                "verification_status",
                "summary",
            ],
            "artifact_types": sorted(ARTIFACT_BUCKETS.keys()),
        }
        self.schema_path.parent.mkdir(parents=True, exist_ok=True)
        self.schema_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(self.schema_path)

    def register_artifact(
        self,
        *,
        title: str,
        body: str,
        artifact_type: str = "workflow",
        tags: list[str] | None = None,
        source: str = "local_repo",
    ) -> LaneWriteResult:
        bucket = ARTIFACT_BUCKETS.get(artifact_type, "workflows")
        path = self.external_brain_dir / "procedural" / bucket / f"{_slugify(title) or 'artifact'}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        schema_path = self.write_schema()
        summary = body.strip().splitlines()[0][:240] if body.strip() else title
        lines = [
            f"# {title}",
            f"## Source: {source}",
            "## Source Type: workflow",
            f"## Captured At: {_utc_now()}",
            "## Trust Score: 0.9",
            "## Verification Status: verified",
            f"## Tags: {', '.join(sorted(dict.fromkeys((tags or []) + ['procedural_brain', artifact_type])))}",
            "## Summary",
            summary,
            "",
            "## Procedure",
            body.strip() or "No procedure body provided.",
            "",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")
        return LaneWriteResult(path=str(path), schema_path=schema_path)

    def promote_legacy_artifacts(self) -> dict[str, Any]:
        legacy_root = self.external_brain_dir / "skills_library"
        promoted_paths: list[str] = []
        if legacy_root.exists():
            for path in sorted(legacy_root.rglob("*")):
                if not path.is_file():
                    continue
                if path.suffix.lower() not in {".md", ".txt", ".json"}:
                    continue
                relative = path.relative_to(legacy_root)
                bucket = LEGACY_PROCEDURAL_MAP.get(relative.parts[0], "workflows")
                destination = self.external_brain_dir / "procedural" / bucket / relative.name
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    continue
                destination.write_text(path.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
                promoted_paths.append(str(destination))

        payload = {
            "updated_at": _utc_now(),
            "schema_path": self.write_schema(),
            "promoted_count": len(promoted_paths),
            "promoted_paths": promoted_paths,
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload


class UserBrainManager:
    def __init__(
        self,
        *,
        external_brain_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.external_brain_dir = Path(external_brain_dir or settings.external_brain_dir)
        self.policy_path = self.external_brain_dir / "control" / "retention_rules" / "user_brain_policy.json"

    def write_policy(self) -> str:
        payload = {
            "artifact": "user_brain_policy",
            "updated_at": _utc_now(),
            "retention": {
                "profile": "keep",
                "preferences": "keep",
                "long_term_goals": "review",
                "episodic_notes": "expire_if_unconfirmed",
            },
            "confirmation_required_for_canonical_memory": True,
        }
        self.policy_path.parent.mkdir(parents=True, exist_ok=True)
        self.policy_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(self.policy_path)

    def write_profile(self, payload: dict[str, Any]) -> LaneWriteResult:
        return self._write_json("profile/profile.json", payload)

    def write_preferences(self, payload: dict[str, Any]) -> LaneWriteResult:
        return self._write_json("preferences/preferences.json", payload)

    def write_goal(self, *, title: str, detail: str, tags: list[str] | None = None) -> LaneWriteResult:
        return self._write_markdown(
            bucket="long_term_goals",
            title=title,
            body=detail,
            tags=(tags or []) + ["user_brain", "long_term_goal"],
            verification_status="verified",
            trust_score=0.82,
        )

    def write_note(
        self,
        *,
        title: str,
        body: str,
        confirmed: bool = False,
        tags: list[str] | None = None,
    ) -> LaneWriteResult:
        return self._write_markdown(
            bucket="episodic_notes",
            title=title,
            body=body,
            tags=(tags or []) + ["user_brain", "episodic_note"],
            verification_status="verified" if confirmed else "draft",
            trust_score=0.78 if confirmed else 0.52,
        )

    def _write_json(self, relative_path: str, payload: dict[str, Any]) -> LaneWriteResult:
        path = self.external_brain_dir / "user" / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        schema_path = self.write_policy()
        envelope = {
            "updated_at": _utc_now(),
            "lane": "user",
            "payload": payload,
        }
        path.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
        return LaneWriteResult(path=str(path), schema_path=schema_path)

    def _write_markdown(
        self,
        *,
        bucket: str,
        title: str,
        body: str,
        tags: list[str],
        verification_status: str,
        trust_score: float,
    ) -> LaneWriteResult:
        path = self.external_brain_dir / "user" / bucket / f"{_slugify(title) or 'note'}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        schema_path = self.write_policy()
        lines = [
            f"# {title}",
            "## Source: user_confirmed_memory",
            "## Source Type: user_memory",
            f"## Captured At: {_utc_now()}",
            f"## Trust Score: {round(trust_score, 3)}",
            f"## Verification Status: {verification_status}",
            f"## Tags: {', '.join(sorted(dict.fromkeys(tags)))}",
            "## Summary",
            body.strip().splitlines()[0][:240] if body.strip() else title,
            "",
            "## Detail",
            body.strip() or "No detail provided.",
            "",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")
        return LaneWriteResult(path=str(path), schema_path=schema_path)


def _slugify(value: str) -> str:
    lowered = value.lower().strip()
    return re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
