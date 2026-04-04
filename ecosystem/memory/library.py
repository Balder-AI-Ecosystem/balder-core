import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ecosystem.config.settings import ROOT_DIR, get_settings


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{3,}")
DOC_TAGS_RE = re.compile(r"^##\s*Tags:\s*(.+)$", re.MULTILINE)
DOC_SOURCE_RE = re.compile(r"^##\s*Source:\s*(.+)$", re.MULTILINE)
DOC_DATE_RE = re.compile(r"^##\s*Date:\s*(.+)$", re.MULTILINE)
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
}


@dataclass
class LibraryDocument:
    path: str
    zone: str
    source: str
    score: float
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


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
        for path in self._iter_documents():
            zone = self._resolve_zone(path)
            counts[zone] = counts.get(zone, 0) + 1
        return {
            "source": self.source,
            "root": str(self.root),
            "documents": sum(counts.values()),
            "zones": counts,
        }

    def search(self, query: str, *, top_k: int | None = None) -> list[LibraryDocument]:
        query_tokens = set(_tokenize(query))
        if not query_tokens:
            return []

        limit = top_k or int(self.config.get("max_context_files", 4))
        results: list[LibraryDocument] = []
        for path in self._iter_documents():
            text = _read_text(path)
            doc_tokens = set(_tokenize(text))
            overlap = len(query_tokens.intersection(doc_tokens))
            if overlap <= 0:
                continue

            zone = self._resolve_zone(path)
            metadata = self._extract_metadata(path, text)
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
                )
            )

        results.sort(key=lambda item: item.score, reverse=True)
        return results[:limit]

    def build_context(self, query: str, *, top_k: int | None = None) -> tuple[str, list[LibraryDocument]]:
        hits = self.search(query, top_k=top_k)
        if not hits:
            return "", []

        blocks = []
        for hit in hits:
            header = f"[SOURCE] {hit.source}:{hit.path} | zone={hit.zone} | score={hit.score}"
            blocks.append(f"{header}\n{hit.text}")
        return "\n\n".join(blocks), hits

    def _iter_documents(self) -> list[Path]:
        allowed = set(self.config.get("allowed_extensions", [".md", ".txt", ".json"]))
        return [
            path
            for path in sorted(self.root.rglob("*"))
            if path.is_file() and path.suffix.lower() in allowed
        ]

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

    def _weight_for_zone(self, zone: str) -> float:
        weights = self.config.get("zone_weights", {})
        if zone in weights:
            return float(weights[zone])

        top = zone.split(".", 1)[0]
        return float(weights.get(top, 1.0))

    def _metadata_bonus(self, metadata: dict[str, Any]) -> float:
        bonus = 0.0
        if metadata.get("tags"):
            bonus += 0.4
        if metadata.get("source"):
            bonus += 0.2
        if metadata.get("summary"):
            bonus += 0.6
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

        tags = DOC_TAGS_RE.search(text)
        source = DOC_SOURCE_RE.search(text)
        date = DOC_DATE_RE.search(text)
        summary = DOC_SUMMARY_RE.search(text)

        if tags:
            metadata["tags"] = tags.group(1).strip()
        if source:
            metadata["source"] = source.group(1).strip()
        if date:
            metadata["date"] = date.group(1).strip()
        if summary:
            metadata["summary"] = " ".join(summary.group(1).strip().split())[:500]
        return metadata

    def _create_tree(self, base: Path, tree: dict[str, Any]) -> None:
        for name, subtree in tree.items():
            current = base / name
            current.mkdir(parents=True, exist_ok=True)
            if isinstance(subtree, dict):
                self._create_tree(current, subtree)


def _tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in TOKEN_RE.finditer(text)]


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
        super().__init__(
            root=root or settings.external_brain_dir,
            config_path=config_path or (ROOT_DIR / "config" / "external_brain.json"),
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
