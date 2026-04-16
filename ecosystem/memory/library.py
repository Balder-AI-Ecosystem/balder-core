import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.memory.hybrid import HybridIndexManager
from ecosystem.config.settings import ROOT_DIR, get_settings


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{3,}")
DOC_TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
DOC_TAGS_RE = re.compile(r"^##\s*Tags:\s*(.+)$", re.MULTILINE)
DOC_SOURCE_RE = re.compile(r"^##\s*Source:\s*(.+)$", re.MULTILINE)
DOC_SOURCE_TYPE_RE = re.compile(r"^##\s*Source Type:\s*(.+)$", re.MULTILINE)
DOC_DATE_RE = re.compile(r"^##\s*Date:\s*(.+)$", re.MULTILINE)
DOC_CAPTURED_AT_RE = re.compile(r"^##\s*Captured At:\s*(.+)$", re.MULTILINE)
DOC_FRESH_UNTIL_RE = re.compile(r"^##\s*Fresh Until:\s*(.+)$", re.MULTILINE)
DOC_TRUST_SCORE_RE = re.compile(r"^##\s*Trust Score:\s*(.+)$", re.MULTILINE)
DOC_VERIFICATION_RE = re.compile(r"^##\s*Verification Status:\s*(.+)$", re.MULTILINE)
DOC_RELATED_ENTITIES_RE = re.compile(r"^##\s*Related Entities:\s*(.+)$", re.MULTILINE)
DOC_SUMMARY_RE = re.compile(r"^##\s*Summary\s*(.+?)(?:^##\s|\Z)", re.MULTILINE | re.DOTALL)

LOCAL_SCAFFOLD: dict[str, Any] = {
    "facts": {},
    "notes": {},
    "references": {},
    "workflows": {},
    "sessions": {},
}

EXTERNAL_BRAIN_SCAFFOLD: dict[str, Any] = {
    "core_knowledge": {
        "mathematics": {},
        "physics": {},
        "chemistry": {},
        "biology": {},
        "computer_science": {},
        "philosophy": {},
        "economics": {},
    },
    "engineering": {
        "software_engineering": {
            "backend": {},
            "frontend": {},
            "system_design": {},
            "devops": {},
            "testing": {},
        },
        "ai_ml": {
            "llm": {},
            "rag": {},
            "agent_systems": {},
            "computer_vision": {},
            "nlp": {},
            "reinforcement_learning": {},
        },
        "robotics": {},
    },
    "projects": {
        "ai_dev_system": {
            "architecture": {},
            "agents": {},
            "pipeline": {},
            "experiments": {},
            "logs": {},
        },
        "content_factory": {},
        "other_projects": {},
    },
    "knowledge_base": {
        "concepts": {},
        "summaries": {},
        "embeddings": {},
        "vector_db_snapshots": {},
        "qa_pairs": {},
    },
    "raw_data": {
        "books": {},
        "research_papers": {},
        "articles": {},
        "videos": {},
        "transcripts": {},
    },
    "skills_library": {
        "coding_skills": {},
        "reasoning_patterns": {},
        "prompt_templates": {},
        "workflows": {},
        "automation_scripts": {},
    },
    "memory": {
        "episodic_memory": {},
        "semantic_memory": {},
        "working_memory_cache": {},
        "failures_lessons": {},
    },
    "graph_system": {
        "entities": {},
        "relationships": {},
        "architecture_graph": {},
        "dependency_graph": {},
        "decision_graph": {},
    },
    "evaluation": {
        "benchmarks": {},
        "test_cases": {},
        "hallucination_tests": {},
        "performance_logs": {},
    },
    "knowledge_expansion": {
        "crawlers": {},
        "search_results": {},
        "filtered_knowledge": {},
        "auto_updates": {},
    },
    "indexing": {
        "chunked_data": {},
        "metadata": {},
        "keyword_index": {},
        "semantic_index": {},
    },
    "configs": {
        "ingestion_rules": {},
        "tagging_system": {},
        "scoring_rules": {},
        "retrieval_strategies": {},
    },
    "world": {
        "raw": {
            "auto_updates": {},
        },
        "filtered": {
            "signals": {},
        },
        "canonical": {
            "concepts": {},
            "summaries": {},
            "qa_pairs": {},
            "references": {},
        },
        "domain": {
            "mathematics": {},
            "computer_science": {},
            "ai_ml": {},
            "engineering": {},
            "projects": {},
        },
    },
    "self": {
        "system_map": {
            "architecture": {},
            "dependencies": {},
            "relationships": {},
            "decisions": {},
            "entities": {},
        },
        "capability": {},
        "incidents": {
            "lessons": {},
        },
        "constraints": {},
    },
    "procedural": {
        "workflows": {},
        "prompt_patterns": {},
        "coding_playbooks": {},
        "automation": {},
    },
    "user": {
        "profile": {},
        "preferences": {},
        "long_term_goals": {},
        "episodic_notes": {},
    },
    "index": {
        "chunk_store": {},
        "metadata": {},
        "keyword": {},
        "semantic": {},
        "graph_cache": {},
    },
    "control": {
        "ingestion_rules": {},
        "retrieval_rules": {},
        "scoring_rules": {},
        "freshness_rules": {},
        "retention_rules": {},
        "compute_profiles": {},
        "degradation_policies": {},
    },
}


@dataclass
class LibraryDocument:
    path: str
    zone: str
    source: str
    score: float
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    lane: str = ""
    canonical_zone: str = ""


class SearchLibrary:
    def __init__(
        self,
        *,
        root: Path,
        config_path: Path,
        scaffold: dict[str, Any],
        source: str,
        default_zone_weights: dict[str, float],
    ) -> None:
        self.root = root
        self.config_path = config_path
        self.scaffold = scaffold
        self.source = source
        self.default_zone_weights = default_zone_weights
        self.config = self._load_config()
        self.ensure_structure()

    def ensure_structure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self._create_tree(self.root, self.scaffold)

    def status(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        lane_counts: dict[str, int] = {}
        canonical_counts: dict[str, int] = {}
        for path in self._iter_documents():
            zone = self._resolve_zone(path)
            lane = self._resolve_lane(path, zone=zone)
            canonical_zone = self._resolve_canonical_zone(path, zone=zone)
            counts[zone] = counts.get(zone, 0) + 1
            lane_counts[lane] = lane_counts.get(lane, 0) + 1
            canonical_counts[canonical_zone] = canonical_counts.get(canonical_zone, 0) + 1
        return {
            "source": self.source,
            "root": str(self.root),
            "documents": sum(counts.values()),
            "zones": counts,
            "lanes": lane_counts,
            "canonical_zones": canonical_counts,
        }

    def search(
        self,
        query: str,
        *,
        top_k: int | None = None,
        lane: str | None = None,
        use_hybrid: bool = False,
    ) -> list[LibraryDocument]:
        query_tokens = set(_tokenize(query))
        if not query_tokens:
            return []

        limit = top_k or int(self.config.get("max_context_files", 4))
        if use_hybrid and self.source == "external_brain":
            return self._hybrid_search(query, top_k=limit, lane=lane)

        results: list[LibraryDocument] = []
        for path in self._iter_documents():
            zone = self._resolve_zone(path)
            doc_lane = self._resolve_lane(path, zone=zone)
            if lane and doc_lane != lane:
                continue

            text = _read_text(path)
            doc_tokens = set(_tokenize(text))
            overlap = len(query_tokens.intersection(doc_tokens))
            if overlap <= 0:
                continue

            canonical_zone = self._resolve_canonical_zone(path, zone=zone)
            metadata = self._extract_metadata(path, text)
            metadata = self._enrich_metadata(metadata, path=path, zone=zone, lane=doc_lane)
            score = float(overlap)
            score *= float(self._weight_for_zone(zone))
            score += self._metadata_bonus(metadata)

            results.append(
                LibraryDocument(
                    path=path.relative_to(self.root).as_posix(),
                    zone=zone,
                    source=self.source,
                    score=round(score, 3),
                    text=text[:4000],
                    metadata=metadata,
                    lane=doc_lane,
                    canonical_zone=canonical_zone,
                )
            )

        results.sort(key=lambda item: item.score, reverse=True)
        return results[:limit]

    def build_context(
        self,
        query: str,
        *,
        top_k: int | None = None,
        lane: str | None = None,
    ) -> tuple[str, list[LibraryDocument]]:
        hits = self.search(query, top_k=top_k, lane=lane)
        if not hits:
            return "", []

        blocks = []
        for hit in hits:
            header = (
                f"[SOURCE] {hit.source}:{hit.path} | lane={hit.lane} "
                f"| zone={hit.zone} | score={hit.score}"
            )
            blocks.append(f"{header}\n{hit.text}")
        return "\n\n".join(blocks), hits

    def _iter_documents(self) -> list[Path]:
        allowed = set(self.config.get("allowed_extensions", [".md", ".txt", ".json"]))
        documents: list[Path] = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in allowed:
                continue
            relative = path.relative_to(self.root).as_posix()
            if self.source == "external_brain" and relative.startswith("index/"):
                continue
            documents.append(path)
        return documents

    def _resolve_zone(self, path: Path) -> str:
        relative = path.relative_to(self.root)
        parts = relative.parts[:-1]
        if not parts:
            return "root"

        candidates = [".".join(parts[:idx]) for idx in range(len(parts), 0, -1)]
        weights = self.config.get("zone_weights", {})
        for candidate in candidates:
            if candidate in weights:
                return candidate
        if len(parts) >= 2:
            return ".".join(parts[:2])
        return parts[0]

    def _resolve_canonical_zone(self, path: Path, *, zone: str | None = None) -> str:
        return zone or self._resolve_zone(path)

    def _resolve_lane(self, path: Path, *, zone: str | None = None) -> str:
        resolved_zone = self._resolve_canonical_zone(path, zone=zone)
        if self.source == "local":
            return "local"
        return resolved_zone.split(".", 1)[0]

    def _weight_for_zone(self, zone: str) -> float:
        weights = self.config.get("zone_weights", {})
        if zone in weights:
            return float(weights[zone])

        top = zone.split(".", 1)[0]
        return float(weights.get(top, 1.0))

    def _metadata_bonus(self, metadata: dict[str, Any]) -> float:
        config = self.config.get("metadata_bonus", {}) if isinstance(self.config.get("metadata_bonus"), dict) else {}
        bonus = 0.0
        if metadata.get("tags"):
            bonus += float(config.get("tags", 0.4))
        if metadata.get("source"):
            bonus += float(config.get("source", 0.2))
        if metadata.get("summary"):
            bonus += float(config.get("summary", 0.6))

        source_type_bonus = config.get("source_type", {}) if isinstance(config.get("source_type"), dict) else {}
        verification_bonus = (
            config.get("verification_status", {})
            if isinstance(config.get("verification_status"), dict)
            else {}
        )
        freshness_bonus = config.get("freshness", {}) if isinstance(config.get("freshness"), dict) else {}
        source_type = str(metadata.get("source_type") or "").lower()
        verification_status = str(metadata.get("verification_status") or "").lower()
        trust_score = _coerce_float(metadata.get("trust_score"))

        bonus += float(source_type_bonus.get(source_type, 0.0))
        bonus += float(verification_bonus.get(verification_status, 0.0))
        if trust_score is not None:
            bonus += trust_score * float(config.get("trust_score_multiplier", 0.35))
        bonus += _freshness_bonus(metadata.get("fresh_until"), freshness_bonus)
        return bonus

    def _load_config(self) -> dict[str, Any]:
        default = {
            "allowed_extensions": [".md", ".txt", ".json"],
            "max_context_files": 4,
            "zone_weights": dict(self.default_zone_weights),
        }
        if not self.config_path.exists():
            return default

        with self.config_path.open("r", encoding="utf-8") as handle:
            loaded = json.load(handle)

        config = dict(default)
        config.update(loaded)
        zone_weights = dict(default["zone_weights"])
        zone_weights.update(loaded.get("zone_weights", {}))
        config["zone_weights"] = zone_weights
        return config

    def _extract_metadata(self, path: Path, text: str) -> dict[str, Any]:
        metadata: dict[str, Any] = {"suffix": path.suffix.lower()}
        if path.suffix.lower() != ".md":
            return metadata

        title = DOC_TITLE_RE.search(text)
        tags = DOC_TAGS_RE.search(text)
        source = DOC_SOURCE_RE.search(text)
        source_type = DOC_SOURCE_TYPE_RE.search(text)
        date = DOC_DATE_RE.search(text)
        captured_at = DOC_CAPTURED_AT_RE.search(text)
        fresh_until = DOC_FRESH_UNTIL_RE.search(text)
        trust_score = DOC_TRUST_SCORE_RE.search(text)
        verification_status = DOC_VERIFICATION_RE.search(text)
        related_entities = DOC_RELATED_ENTITIES_RE.search(text)
        summary = DOC_SUMMARY_RE.search(text)

        if title:
            metadata["title"] = title.group(1).strip()
        if tags:
            metadata["tags"] = tags.group(1).strip()
        if source:
            metadata["source"] = source.group(1).strip()
        if source_type:
            metadata["source_type"] = source_type.group(1).strip()
        if date:
            metadata["date"] = date.group(1).strip()
        if captured_at:
            metadata["captured_at"] = captured_at.group(1).strip()
        if fresh_until:
            metadata["fresh_until"] = fresh_until.group(1).strip()
        if trust_score:
            value = _coerce_float(trust_score.group(1).strip())
            if value is not None:
                metadata["trust_score"] = value
        if verification_status:
            metadata["verification_status"] = verification_status.group(1).strip()
        if related_entities:
            metadata["related_entities"] = related_entities.group(1).strip()
        if summary:
            metadata["summary"] = " ".join(summary.group(1).strip().split())[:500]
        return metadata

    def _enrich_metadata(
        self,
        metadata: dict[str, Any],
        *,
        path: Path,
        zone: str,
        lane: str,
    ) -> dict[str, Any]:
        enriched = dict(metadata)
        canonical_zone = self._resolve_canonical_zone(path, zone=zone)
        enriched["lane"] = lane
        enriched["canonical_zone"] = canonical_zone
        enriched.setdefault("source", "local_repo" if self.source == "local" else self.source)
        enriched.setdefault("source_type", self._infer_source_type(zone=zone, canonical_zone=canonical_zone, lane=lane))
        enriched.setdefault(
            "verification_status",
            self._infer_verification_status(zone=zone, canonical_zone=canonical_zone, lane=lane),
        )
        if enriched.get("trust_score") is None:
            enriched["trust_score"] = self._infer_trust_score(zone=zone, canonical_zone=canonical_zone, lane=lane)
        elif isinstance(enriched.get("trust_score"), str):
            parsed = _coerce_float(enriched.get("trust_score"))
            if parsed is not None:
                enriched["trust_score"] = parsed
        if "captured_at" not in enriched and "date" in enriched:
            enriched["captured_at"] = enriched["date"]
        return enriched

    def _infer_source_type(self, *, zone: str, canonical_zone: str, lane: str) -> str:
        if self.source == "local":
            return "local_repo"
        if zone.startswith("raw_data") or canonical_zone.startswith("world.raw"):
            return "raw"
        if canonical_zone.startswith("world.filtered"):
            return "filtered"
        if zone.startswith("skills_library") or canonical_zone.startswith("procedural"):
            return "workflow"
        if canonical_zone.startswith("user"):
            return "user_memory"
        if zone.startswith("graph_system") or canonical_zone.startswith("self"):
            return "system_map"
        if zone.startswith("knowledge_expansion.filtered_knowledge"):
            return "filtered"
        if zone.startswith("evaluation"):
            return "eval"
        if zone.startswith("configs"):
            return "policy"
        if zone.startswith("indexing"):
            return "index"
        if lane == "world":
            return "canonical"
        return "reference"

    def _infer_verification_status(self, *, zone: str, canonical_zone: str, lane: str) -> str:
        if self.source == "local":
            return "verified"
        if zone.startswith("raw_data") or canonical_zone.startswith("world.raw"):
            return "raw"
        if canonical_zone.startswith("world.filtered"):
            return "triaged"
        if zone.startswith("knowledge_expansion.filtered_knowledge"):
            return "triaged"
        if canonical_zone.startswith("user"):
            return "verified"
        if lane in {"self", "procedural", "world"}:
            return "verified"
        return "draft"

    def _infer_trust_score(self, *, zone: str, canonical_zone: str, lane: str) -> float:
        if self.source == "local":
            return 0.95
        if zone.startswith("raw_data") or canonical_zone.startswith("world.raw"):
            return 0.2
        if canonical_zone.startswith("world.filtered"):
            return 0.55
        if zone.startswith("knowledge_expansion.filtered_knowledge"):
            return 0.55
        if zone.startswith("evaluation") or zone.startswith("configs") or zone.startswith("indexing"):
            return 0.35
        if lane == "user":
            return 0.7
        if lane == "procedural":
            return 0.85
        if lane in {"world", "self"}:
            return 0.88
        return 0.6

    def _hybrid_search(
        self,
        query: str,
        *,
        top_k: int,
        lane: str | None,
    ) -> list[LibraryDocument]:
        manager = HybridIndexManager(root=self.root, config_path=self.config_path)
        results = manager.search(query, lane=lane, top_k=top_k)
        documents: list[LibraryDocument] = []
        for item in results:
            metadata = dict(item.get("metadata") or {})
            score = float(item.get("score") or 0.0) + self._metadata_bonus(metadata)
            documents.append(
                LibraryDocument(
                    path=str(item.get("path") or ""),
                    zone=str(item.get("zone") or "root"),
                    source=self.source,
                    score=round(score, 3),
                    text=str(item.get("text") or ""),
                    metadata=metadata,
                    lane=str(item.get("lane") or ""),
                    canonical_zone=str(item.get("canonical_zone") or item.get("zone") or "root"),
                )
            )
        return documents

    def _create_tree(self, base: Path, tree: dict[str, Any]) -> None:
        for name, subtree in tree.items():
            current = base / name
            current.mkdir(parents=True, exist_ok=True)
            if isinstance(subtree, dict):
                self._create_tree(current, subtree)


def _tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in TOKEN_RE.finditer(text)]


def _coerce_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        try:
            parsed = datetime.fromisoformat(f"{normalized}T00:00:00+00:00")
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _freshness_bonus(value: Any, config: dict[str, Any]) -> float:
    parsed = _parse_datetime(value)
    if parsed is None:
        return 0.0
    if parsed >= datetime.now(timezone.utc):
        return float(config.get("fresh_bonus", 0.25))
    return -float(config.get("stale_penalty", 0.35))


def _read_text(path: Path) -> str:
    if path.suffix.lower() == ".json":
        with path.open("r", encoding="utf-8") as handle:
            return json.dumps(json.load(handle), ensure_ascii=False)
    with path.open("r", encoding="utf-8") as handle:
        return handle.read()


class LocalKnowledgeLibrary(SearchLibrary):
    def __init__(self, root: Path | None = None, config_path: Path | None = None) -> None:
        settings = get_settings()
        super().__init__(
            root=root or settings.knowledge_dir,
            config_path=config_path or (ROOT_DIR / "config" / "local_knowledge.json"),
            scaffold=LOCAL_SCAFFOLD,
            source="local",
            default_zone_weights={
                "references": 3.2,
                "facts": 3.0,
                "workflows": 2.7,
                "notes": 2.2,
                "sessions": 1.4,
            },
        )


class ExternalBrainLibrary(SearchLibrary):
    def __init__(self, root: Path | None = None, config_path: Path | None = None) -> None:
        settings = get_settings()
        resolved_config = config_path or (ROOT_DIR / "config" / "external_brain_v2.json")
        if not resolved_config.exists():
            resolved_config = ROOT_DIR / "config" / "external_brain.json"
        super().__init__(
            root=root or settings.external_brain_dir,
            config_path=resolved_config,
            scaffold=EXTERNAL_BRAIN_SCAFFOLD,
            source="external_brain",
            default_zone_weights={
                "knowledge_base.summaries": 3.2,
                "knowledge_base.concepts": 3.0,
                "graph_system.architecture_graph": 3.1,
                "graph_system.dependency_graph": 2.9,
                "graph_system.relationships": 2.8,
                "graph_system.decision_graph": 2.7,
                "graph_system.entities": 2.6,
                "skills_library": 2.8,
                "engineering.ai_ml": 2.7,
                "engineering.software_engineering": 2.5,
                "core_knowledge": 2.2,
                "projects.ai_dev_system.architecture": 2.4,
                "memory.semantic_memory": 2.0,
                "memory.episodic_memory": 1.4,
                "evaluation.benchmarks": 1.6,
                "raw_data": 0.7,
            },
        )

    def _resolve_canonical_zone(self, path: Path, *, zone: str | None = None) -> str:
        resolved_zone = zone or self._resolve_zone(path)
        compatibility_map = (
            self.config.get("compatibility_map", {})
            if isinstance(self.config.get("compatibility_map"), dict)
            else {}
        )
        for prefix in sorted(compatibility_map, key=len, reverse=True):
            target = str(compatibility_map[prefix])
            if resolved_zone == prefix:
                return target
            if resolved_zone.startswith(prefix + "."):
                suffix = resolved_zone[len(prefix) + 1 :]
                return f"{target}.{suffix}"
        return resolved_zone

    def _resolve_lane(self, path: Path, *, zone: str | None = None) -> str:
        resolved_zone = zone or self._resolve_zone(path)
        canonical_zone = self._resolve_canonical_zone(path, zone=resolved_zone)
        lane_aliases = self.config.get("lane_aliases", {}) if isinstance(self.config.get("lane_aliases"), dict) else {}
        for lane, aliases in lane_aliases.items():
            if not isinstance(aliases, list):
                continue
            ordered_aliases = sorted((str(item) for item in aliases), key=len, reverse=True)
            for alias in ordered_aliases:
                if canonical_zone == alias or canonical_zone.startswith(alias + "."):
                    return str(lane)
                if resolved_zone == alias or resolved_zone.startswith(alias + "."):
                    return str(lane)
        return canonical_zone.split(".", 1)[0]
