from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings

TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{3,}")
SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9_.-]+")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|token|secret|password|passwd|authorization|bearer)\b\s*[:=]\s*\S+"
)


@dataclass
class BehavioralSkillDocument:
    skill_id: str
    title: str
    trigger: str
    context: str
    steps: list[str]
    evidence: list[str]
    failure_modes: list[str]
    rollback_retire_rule: str
    source_task_id: str
    source_trace_id: str = ""
    outcome: str = "pass"
    status: str = "active"
    created_at: str = ""
    updated_at: str = ""
    use_count: int = 0
    tags: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        if not self.created_at:
            self.created_at = now
        if not self.updated_at:
            self.updated_at = self.created_at

    def validate(self) -> list[str]:
        issues: list[str] = []
        required_strings = {
            "skill_id": self.skill_id,
            "title": self.title,
            "trigger": self.trigger,
            "context": self.context,
            "rollback_retire_rule": self.rollback_retire_rule,
            "source_task_id": self.source_task_id,
        }
        for field_name, value in required_strings.items():
            if not str(value or "").strip():
                issues.append(f"missing_{field_name}")
        if not self.steps:
            issues.append("missing_steps")
        if not self.evidence:
            issues.append("missing_evidence")
        if not self.failure_modes:
            issues.append("missing_failure_modes")
        if self.outcome != "pass":
            issues.append("outcome_not_pass")
        if self.status not in {"active", "retired", "merged"}:
            issues.append(f"invalid_status:{self.status}")
        return issues

    def to_markdown(self) -> str:
        lines = [
            f"# {self.title}",
            "",
            "## Metadata",
            "",
            f"- Skill ID: `{self.skill_id}`",
            f"- Status: `{self.status}`",
            f"- Outcome: `{self.outcome}`",
            f"- Source task: `{self.source_task_id}`",
            f"- Source trace: `{self.source_trace_id or 'n/a'}`",
            f"- Created at: `{self.created_at}`",
            f"- Updated at: `{self.updated_at}`",
            f"- Tags: {', '.join(self.tags) if self.tags else 'n/a'}",
            "",
            "## Trigger",
            "",
            self.trigger,
            "",
            "## Context",
            "",
            self.context,
            "",
            "## Steps",
            "",
        ]
        lines.extend(f"{index}. {step}" for index, step in enumerate(self.steps, start=1))
        lines.extend(["", "## Evidence", ""])
        lines.extend(f"- {item}" for item in self.evidence)
        lines.extend(["", "## Failure Modes", ""])
        lines.extend(f"- {item}" for item in self.failure_modes)
        lines.extend(["", "## Rollback Retire Rule", "", self.rollback_retire_rule, ""])
        return "\n".join(lines)

    def searchable_text(self) -> str:
        return "\n".join(
            [
                self.title,
                self.trigger,
                self.context,
                "\n".join(self.steps),
                "\n".join(self.evidence),
                "\n".join(self.failure_modes),
                " ".join(self.tags),
            ]
        )

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BehavioralSkillGateDecision:
    allowed: bool
    reason: str
    issues: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BehavioralSkillRetrievalHit:
    skill_id: str
    title: str
    score: float
    path: str
    evidence: list[str]
    trigger: str
    steps: list[str]

    def to_trace_decision(self) -> dict[str, Any]:
        return {
            "source": "behavioral_skill_library",
            "skill_id": self.skill_id,
            "title": self.title,
            "score": self.score,
            "path": self.path,
            "evidence": list(self.evidence),
            "applied_steps": list(self.steps),
        }


class BehavioralSkillQualityGate:
    def evaluate(self, transcript: dict[str, Any], document: BehavioralSkillDocument) -> BehavioralSkillGateDecision:
        issues = document.validate()
        if not _transcript_passed(transcript):
            issues.append("transcript_not_pass")
        sensitive_paths = _sensitive_paths(transcript)
        if sensitive_paths:
            issues.append("sensitive_data_detected:" + ",".join(sensitive_paths[:5]))
        if issues:
            return BehavioralSkillGateDecision(False, "quality_gate_failed", issues)
        return BehavioralSkillGateDecision(True, "quality_gate_passed", [])


class BehavioralSkillLibrary:
    def __init__(
        self,
        *,
        root: Path | None = None,
        index_path: Path | None = None,
        quality_gate: BehavioralSkillQualityGate | None = None,
    ) -> None:
        settings = get_settings()
        self.root = root or (settings.knowledge_dir / "workflows" / "behavioral_skills")
        self.index_path = index_path or (settings.state_dir / "behavioral_skill_index.json")
        self.quality_gate = quality_gate or BehavioralSkillQualityGate()
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_path.parent.mkdir(parents=True, exist_ok=True)

    def create_from_successful_task(
        self,
        *,
        task_id: str,
        title: str,
        trigger: str,
        context: str,
        steps: list[str],
        evidence: list[str],
        failure_modes: list[str] | None = None,
        rollback_retire_rule: str = "Retire this skill if it fails twice for similar tasks or its evidence is stale.",
        transcript: dict[str, Any] | None = None,
        trace_id: str = "",
        tags: list[str] | None = None,
    ) -> tuple[BehavioralSkillDocument | None, BehavioralSkillGateDecision]:
        transcript_payload = dict(transcript or {})
        transcript_payload.setdefault("status", "completed")
        transcript_payload.setdefault("outcome", "pass")
        transcript_payload.setdefault("success", True)
        skill_id = _skill_id(task_id=task_id, trigger=trigger, steps=steps)
        document = BehavioralSkillDocument(
            skill_id=skill_id,
            title=str(title or trigger or task_id).strip(),
            trigger=str(trigger or "").strip(),
            context=str(context or "").strip(),
            steps=[str(item).strip() for item in steps if str(item).strip()],
            evidence=[str(item).strip() for item in evidence if str(item).strip()],
            failure_modes=[str(item).strip() for item in (failure_modes or ["Inputs changed or evidence no longer matches."])],
            rollback_retire_rule=str(rollback_retire_rule or "").strip(),
            source_task_id=str(task_id or "").strip(),
            source_trace_id=str(trace_id or transcript_payload.get("trace_id") or "").strip(),
            tags=[str(item).strip() for item in (tags or []) if str(item).strip()],
        )
        decision = self.quality_gate.evaluate(transcript_payload, document)
        if not decision.allowed:
            return None, decision
        
        if not get_settings().autonomy_enabled:
            return None, BehavioralSkillGateDecision(False, "autonomy_disabled", ["autonomy_is_globally_disabled"])

        self.save(document)
        return document, decision

    def save(self, document: BehavioralSkillDocument) -> Path:
        issues = document.validate()
        if issues:
            raise ValueError(f"invalid_behavioral_skill:{','.join(issues)}")
        path = self._document_path(document.skill_id)
        path.write_text(document.to_markdown(), encoding="utf-8")
        index = self._load_index()
        index[document.skill_id] = {
            **document.as_dict(),
            "path": str(path),
            "tokens": sorted(set(_tokenize(document.searchable_text()))),
        }
        self._write_index(index)
        return path

    def retrieve(self, query: str, *, top_k: int = 3) -> list[BehavioralSkillRetrievalHit]:
        query_tokens = set(_tokenize(query))
        if not query_tokens:
            return []
        hits: list[BehavioralSkillRetrievalHit] = []
        for item in self._load_index().values():
            if str(item.get("status") or "active") != "active":
                continue
            tokens = set(str(token) for token in item.get("tokens", []))
            overlap = len(query_tokens.intersection(tokens))
            if overlap <= 0:
                continue
            score = round(overlap / max(1, len(query_tokens)), 3)
            hits.append(
                BehavioralSkillRetrievalHit(
                    skill_id=str(item.get("skill_id") or ""),
                    title=str(item.get("title") or ""),
                    score=score,
                    path=str(item.get("path") or ""),
                    evidence=list(item.get("evidence") or []),
                    trigger=str(item.get("trigger") or ""),
                    steps=list(item.get("steps") or []),
                )
            )
        hits.sort(key=lambda item: item.score, reverse=True)
        return hits[: max(1, int(top_k or 1))]

    def record_use(self, skill_id: str) -> bool:
        index = self._load_index()
        item = index.get(skill_id)
        if not item:
            return False
        item["use_count"] = int(item.get("use_count") or 0) + 1
        item["updated_at"] = datetime.now(timezone.utc).isoformat()
        self._write_index(index)
        return True

    def cleanup(self, *, max_active: int = 100) -> dict[str, Any]:
        index = self._load_index()
        retired: list[str] = []
        seen_fingerprints: dict[str, str] = {}
        active_items = [
            item for item in index.values() if str(item.get("status") or "active") == "active"
        ]
        active_items.sort(key=lambda item: str(item.get("updated_at") or ""), reverse=True)
        for item in active_items:
            skill_id = str(item.get("skill_id") or "")
            fingerprint = _fingerprint(str(item.get("trigger") or ""))
            if fingerprint in seen_fingerprints:
                item["status"] = "merged"
                item["rollback_retire_rule"] = "Merged into duplicate behavioral skill."
                retired.append(skill_id)
                continue
            seen_fingerprints[fingerprint] = skill_id
        still_active = [
            item for item in active_items if str(item.get("status") or "active") == "active"
        ]
        for item in still_active[max(1, int(max_active or 1)) :]:
            item["status"] = "retired"
            item["rollback_retire_rule"] = "Retired by retention cleanup after active limit was reached."
            retired.append(str(item.get("skill_id") or ""))
        self._write_index(index)
        return {
            "status": "completed",
            "retired_or_merged": retired,
            "active_count": sum(1 for item in index.values() if str(item.get("status") or "") == "active"),
            "index_path": str(self.index_path),
        }

    def _document_path(self, skill_id: str) -> Path:
        safe = SAFE_ID_RE.sub("-", skill_id).strip(".-") or "behavioral-skill"
        return self.root / f"{safe}.md"

    def _load_index(self) -> dict[str, dict[str, Any]]:
        if not self.index_path.exists():
            return {}
        try:
            payload = json.loads(self.index_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return {}
        items = payload.get("items") if isinstance(payload, dict) else {}
        return dict(items) if isinstance(items, dict) else {}

    def _write_index(self, items: dict[str, dict[str, Any]]) -> None:
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "schema": "behavioral_skill_index.v1",
            "items": items,
        }
        self.index_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _transcript_passed(transcript: dict[str, Any]) -> bool:
    status = str(transcript.get("status") or "").strip().lower()
    outcome = str(transcript.get("outcome") or transcript.get("verdict") or "").strip().lower()
    success = transcript.get("success")
    return outcome == "pass" or (status == "completed" and success is True)


def _sensitive_paths(payload: Any, *, prefix: str = "$") -> list[str]:
    paths: list[str] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            key_text = str(key)
            next_prefix = f"{prefix}.{key_text}"
            if _key_is_sensitive(key_text):
                paths.append(next_prefix)
                continue
            paths.extend(_sensitive_paths(value, prefix=next_prefix))
        return paths
    if isinstance(payload, list):
        for index, value in enumerate(payload):
            paths.extend(_sensitive_paths(value, prefix=f"{prefix}[{index}]"))
        return paths
    text = str(payload or "")
    if EMAIL_RE.search(text) or SECRET_RE.search(text):
        paths.append(prefix)
    return paths


def _key_is_sensitive(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(token in normalized for token in ("password", "passwd", "api_key", "token", "secret", "authorization"))


def _tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in TOKEN_RE.finditer(text)]


def _skill_id(*, task_id: str, trigger: str, steps: list[str]) -> str:
    seed = "\n".join([str(task_id or ""), str(trigger or ""), "\n".join(steps)])
    digest = hashlib.sha256(seed.encode("utf-8", errors="ignore")).hexdigest()[:12]
    slug = SAFE_ID_RE.sub("-", str(trigger or task_id or "behavioral-skill").lower()).strip("-._")[:48]
    return f"behavioral.{slug or 'skill'}.{digest}"


def _fingerprint(value: str) -> str:
    tokens = sorted(set(_tokenize(value)))
    return hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()[:16]
