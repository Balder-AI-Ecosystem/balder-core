from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.research.source_registry import infer_source_spec


SENTENCE_RE = re.compile(r"(?<=[.!?;])\s+")
TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{2,}")
STOPWORDS = {
    "about",
    "agent",
    "agents",
    "analysis",
    "and",
    "for",
    "from",
    "into",
    "model",
    "paper",
    "prompt",
    "research",
    "study",
    "system",
    "systems",
    "the",
    "this",
    "with",
}


@dataclass
class KnowledgeClaim:
    claim_id: str
    statement: str
    evidence_refs: list[str]
    confidence: float
    scope: str
    last_verified_at: str


@dataclass
class WorldPromotionResult:
    manifest_path: str
    gap_backlog_path: str
    raw_signal_paths: list[str] = field(default_factory=list)
    filtered_record_paths: list[str] = field(default_factory=list)
    canonical_record_paths: list[str] = field(default_factory=list)
    promoted_count: int = 0
    skipped_count: int = 0


class WorldBrainPromotionPipeline:
    def __init__(
        self,
        *,
        external_brain_dir: Path | None = None,
        state_dir: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.external_brain_dir = Path(external_brain_dir or settings.external_brain_dir)
        self.state_dir = Path(state_dir or settings.state_dir)
        self.manifest_path = self.state_dir / "world_promotion_manifest.json"
        self.gap_backlog_path = self.state_dir / "knowledge_gap_backlog.json"

    def promote(
        self,
        *,
        run_id: str,
        signals: list[dict[str, Any]],
        opportunities: list[Any],
        goals: list[str] | None = None,
    ) -> WorldPromotionResult:
        goals = [str(goal).strip() for goal in (goals or []) if str(goal).strip()]
        raw_root = self.external_brain_dir / "world" / "raw" / "auto_updates" / run_id
        filtered_root = self.external_brain_dir / "world" / "filtered" / "signals" / run_id
        canonical_root = self.external_brain_dir / "world" / "canonical" / "summaries"
        references_root = self.external_brain_dir / "world" / "canonical" / "references"
        for path in (raw_root, filtered_root, canonical_root, references_root):
            path.mkdir(parents=True, exist_ok=True)

        existing = self._load_json(self.manifest_path)
        existing_keys = {str(item.get("dedup_key") or "") for item in existing.get("items", [])}
        opportunities_by_key = {self._dedup_key(item.source_url, item.title): item for item in opportunities}

        raw_paths: list[str] = []
        filtered_paths: list[str] = []
        canonical_paths: list[str] = []
        manifest_items: list[dict[str, Any]] = list(existing.get("items", []))
        gap_items: list[dict[str, Any]] = []
        promoted_count = 0
        skipped_count = 0

        for signal in signals:
            title = str(signal.get("title") or "").strip()
            url = str(signal.get("url") or "").strip()
            if not title and not url:
                continue

            dedup_key = self._dedup_key(url, title)
            slug = self._slug(title or dedup_key)
            opportunity = opportunities_by_key.get(dedup_key)
            source_spec = infer_source_spec(url)
            published = str(signal.get("published") or "") or _utc_now()
            captured_at = _utc_now()
            trust_score = float(signal.get("trust_score") or source_spec.trust_score or 0.55)
            verification = signal.get("verification", {}) if isinstance(signal.get("verification"), dict) else {}
            verification_status = str(verification.get("status") or "VERIFIED")
            verification_score = int(verification.get("score") or 3)
            summary = self._summary(signal)
            related_entities = self._related_entities(title, summary, goals)
            claims = self._extract_claims(
                dedup_key=dedup_key,
                summary=summary,
                source_url=url,
                trust_score=trust_score,
                verification_score=verification_score,
            )
            fresh_until = self._fresh_until(
                published=published,
                source_type=str(signal.get("source_type") or source_spec.source_type),
            )
            tags = [
                "world_brain",
                str(getattr(opportunity, "category", "general_research") or "general_research"),
                str(signal.get("source_id") or source_spec.source_id or "unknown"),
            ]
            tags.extend(_slugify(goal) for goal in goals[:3])
            raw_payload = {
                "run_id": run_id,
                "stage": "raw",
                "captured_at": captured_at,
                "dedup_key": dedup_key,
                "signal": signal,
            }
            filtered_payload = {
                "run_id": run_id,
                "stage": "filtered",
                "captured_at": captured_at,
                "published": published,
                "dedup_key": dedup_key,
                "title": title,
                "source_url": url,
                "source_id": str(signal.get("source_id") or source_spec.source_id),
                "source_type": str(signal.get("source_type") or source_spec.source_type),
                "trust_score": round(trust_score, 3),
                "verification_status": verification_status,
                "verification_score": verification_score,
                "summary": summary,
                "tags": sorted(dict.fromkeys(item for item in tags if item)),
                "related_entities": related_entities,
                "action": str(getattr(opportunity, "action", "study_only") or "study_only"),
                "goal": str(getattr(opportunity, "goal", goals[0] if goals else "AI") or "AI"),
                "claims": [asdict(claim) for claim in claims],
            }

            raw_path = raw_root / f"{slug}.json"
            filtered_path = filtered_root / f"{slug}.json"
            raw_path.write_text(json.dumps(raw_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            filtered_path.write_text(json.dumps(filtered_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            raw_paths.append(str(raw_path))
            filtered_paths.append(str(filtered_path))

            canonical_path = canonical_root / f"{slug}.md"
            reference_path = references_root / f"{slug}.json"
            canonical_exists = dedup_key in existing_keys and canonical_path.exists()
            if canonical_exists:
                skipped_count += 1
            else:
                canonical_path.write_text(
                    self._render_canonical_markdown(
                        title=title or slug,
                        source_url=url,
                        source_type=str(signal.get("source_type") or source_spec.source_type),
                        captured_at=captured_at,
                        fresh_until=fresh_until,
                        trust_score=trust_score,
                        verification_status=verification_status,
                        related_entities=related_entities,
                        summary=summary,
                        tags=tags,
                        claims=claims,
                    ),
                    encoding="utf-8",
                )
                reference_path.write_text(
                    json.dumps(
                        {
                            "title": title,
                            "summary": summary,
                            "source": url,
                            "source_type": str(signal.get("source_type") or source_spec.source_type),
                            "captured_at": captured_at,
                            "fresh_until": fresh_until,
                            "trust_score": round(trust_score, 3),
                            "verification_status": verification_status,
                            "related_entities": related_entities,
                            "claims": [asdict(claim) for claim in claims],
                            "tags": sorted(dict.fromkeys(item for item in tags if item)),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                canonical_paths.append(str(canonical_path))
                promoted_count += 1
                existing_keys.add(dedup_key)

            if opportunity is not None and getattr(opportunity, "action", "") in {"study_only", "defer_capacity"}:
                gap_items.append(
                    {
                        "gap_id": f"gap-{slug}",
                        "created_at": captured_at,
                        "dedup_key": dedup_key,
                        "title": title,
                        "source_url": url,
                        "lane": "world",
                        "status": "open",
                        "recommended_action": getattr(opportunity, "action", "study_only"),
                        "reason": getattr(opportunity, "rationale", "Further verification or capacity is required."),
                    }
                )

            manifest_items.append(
                {
                    "dedup_key": dedup_key,
                    "title": title,
                    "source_url": url,
                    "raw_path": str(raw_path),
                    "filtered_path": str(filtered_path),
                    "canonical_path": str(canonical_path),
                    "reference_path": str(reference_path),
                    "action": str(getattr(opportunity, "action", "study_only") or "study_only"),
                    "promoted": not canonical_exists,
                    "fresh_until": fresh_until,
                    "verification_status": verification_status,
                }
            )

        manifest_payload = {
            "updated_at": _utc_now(),
            "run_id": run_id,
            "promoted_count": promoted_count,
            "skipped_count": skipped_count,
            "items": manifest_items,
        }
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(json.dumps(manifest_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        gap_payload = {
            "updated_at": _utc_now(),
            "run_id": run_id,
            "items": gap_items,
        }
        self.gap_backlog_path.parent.mkdir(parents=True, exist_ok=True)
        self.gap_backlog_path.write_text(json.dumps(gap_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        return WorldPromotionResult(
            manifest_path=str(self.manifest_path),
            gap_backlog_path=str(self.gap_backlog_path),
            raw_signal_paths=raw_paths,
            filtered_record_paths=filtered_paths,
            canonical_record_paths=canonical_paths,
            promoted_count=promoted_count,
            skipped_count=skipped_count,
        )

    def _summary(self, signal: dict[str, Any]) -> str:
        summary = str(signal.get("summary") or "").strip()
        if summary:
            return summary
        title = str(signal.get("title") or "").strip()
        if title:
            return title
        return "External research signal without a normalized summary."

    def _extract_claims(
        self,
        *,
        dedup_key: str,
        summary: str,
        source_url: str,
        trust_score: float,
        verification_score: int,
    ) -> list[KnowledgeClaim]:
        verified_at = _utc_now()
        sentences = [item.strip() for item in SENTENCE_RE.split(summary) if item.strip()]
        if not sentences:
            sentences = [summary.strip()]
        claims: list[KnowledgeClaim] = []
        base_confidence = min(0.96, max(0.35, trust_score * 0.7 + (verification_score / 10.0)))
        for index, sentence in enumerate(sentences[:3], start=1):
            claims.append(
                KnowledgeClaim(
                    claim_id=f"{hashlib.sha1((dedup_key + sentence).encode('utf-8')).hexdigest()[:12]}-{index}",
                    statement=sentence,
                    evidence_refs=[source_url] if source_url else [],
                    confidence=round(base_confidence - ((index - 1) * 0.05), 3),
                    scope="world",
                    last_verified_at=verified_at,
                )
            )
        return claims

    def _related_entities(self, title: str, summary: str, goals: list[str]) -> list[str]:
        values = [title, summary]
        values.extend(goals[:3])
        tokens: list[str] = []
        for value in values:
            for token in TOKEN_RE.findall(value):
                lowered = token.lower()
                if lowered in STOPWORDS or len(lowered) < 4:
                    continue
                tokens.append(lowered)
        return sorted(dict.fromkeys(tokens[:8]))

    def _fresh_until(self, *, published: str, source_type: str) -> str:
        base = _parse_datetime(published) or datetime.now(timezone.utc)
        normalized_type = source_type.lower()
        if normalized_type in {"news", "blog", "article", "rss"}:
            return (base + timedelta(days=30)).isoformat()
        return (base + timedelta(days=90)).isoformat()

    def _dedup_key(self, url: str, title: str) -> str:
        basis = (url or title or "").strip().lower()
        return basis or hashlib.sha1(title.encode("utf-8")).hexdigest()

    def _slug(self, value: str) -> str:
        digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:8]
        stem = _slugify(value)[:72] or "signal"
        return f"{stem}-{digest}"

    def _render_canonical_markdown(
        self,
        *,
        title: str,
        source_url: str,
        source_type: str,
        captured_at: str,
        fresh_until: str,
        trust_score: float,
        verification_status: str,
        related_entities: list[str],
        summary: str,
        tags: list[str],
        claims: list[KnowledgeClaim],
    ) -> str:
        lines = [
            f"# {title}",
            f"## Source: {source_url or 'unknown'}",
            f"## Source Type: {source_type or 'reference'}",
            f"## Captured At: {captured_at}",
            f"## Fresh Until: {fresh_until}",
            f"## Trust Score: {round(trust_score, 3)}",
            f"## Verification Status: {verification_status}",
            f"## Related Entities: {', '.join(related_entities) if related_entities else 'none'}",
            f"## Tags: {', '.join(sorted(dict.fromkeys(item for item in tags if item)))}",
            "## Summary",
            summary,
            "",
            "## Claims",
        ]
        for claim in claims:
            lines.append(
                f"- {claim.statement} [confidence={claim.confidence}; scope={claim.scope}; last_verified_at={claim.last_verified_at}]"
            )
        return "\n".join(lines).strip() + "\n"

    def _load_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}


def _parse_datetime(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _slugify(value: str) -> str:
    lowered = value.lower().strip()
    cleaned = re.sub(r"[^a-z0-9]+", "-", lowered)
    return cleaned.strip("-")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
