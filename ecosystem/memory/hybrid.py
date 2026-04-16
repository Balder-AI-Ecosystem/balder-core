from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Any

from ecosystem.config import get_settings


TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{3,}")
DOC_TITLE_RE = re.compile(r"^#\s+(.+)$", re.MULTILINE)
DOC_RELATED_ENTITIES_RE = re.compile(r"^##\s*Related Entities:\s*(.+)$", re.MULTILINE)
DOC_SUMMARY_RE = re.compile(r"^##\s*Summary\s*(.+?)(?:^##\s|\Z)", re.MULTILINE | re.DOTALL)


@dataclass
class HybridIndexSnapshot:
    updated_at: str
    document_count: int
    keyword_index_path: str
    semantic_index_path: str
    graph_cache_path: str
    metadata_index_path: str
    manifest_path: str


class HybridIndexManager:
    def __init__(
        self,
        *,
        root: Path | None = None,
        config_path: Path | None = None,
    ) -> None:
        settings = get_settings()
        self.root = Path(root or settings.external_brain_dir)
        default_config = settings.root_dir / "config" / "external_brain_v2.json"
        if config_path is None and not default_config.exists():
            default_config = settings.root_dir / "config" / "external_brain.json"
        self.config_path = Path(config_path or default_config)
        self.index_root = self.root / "index"
        self.keyword_index_path = self.index_root / "keyword" / "keyword_index.json"
        self.semantic_index_path = self.index_root / "semantic" / "semantic_index.json"
        self.graph_cache_path = self.index_root / "graph_cache" / "graph_index.json"
        self.metadata_index_path = self.index_root / "metadata" / "documents.json"
        self.manifest_path = self.index_root / "metadata" / "hybrid_index_manifest.json"
        self.config = self._load_config()

    def warm(self) -> HybridIndexSnapshot:
        self.index_root.mkdir(parents=True, exist_ok=True)
        self.keyword_index_path.parent.mkdir(parents=True, exist_ok=True)
        self.semantic_index_path.parent.mkdir(parents=True, exist_ok=True)
        self.graph_cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.metadata_index_path.parent.mkdir(parents=True, exist_ok=True)

        keyword_docs: dict[str, Any] = {}
        semantic_docs: dict[str, Any] = {}
        graph_docs: dict[str, Any] = {}
        metadata_docs: dict[str, Any] = {}

        for path in self._iter_documents():
            text = _read_text(path)
            zone = self._resolve_zone(path)
            canonical_zone = self._resolve_canonical_zone(zone)
            lane = self._resolve_lane(zone=zone, canonical_zone=canonical_zone)
            metadata = self._extract_metadata(path, text)
            preview = self._build_preview(text=text, metadata=metadata)
            relative_path = path.relative_to(self.root).as_posix()
            tokens = _tokenize(text)
            semantic_terms = sorted(_semantic_terms(text))
            related_entities = self._related_entities(metadata, text)

            keyword_docs[relative_path] = {
                "zone": zone,
                "canonical_zone": canonical_zone,
                "lane": lane,
                "tokens": sorted(set(tokens)),
                "token_count": len(tokens),
            }
            semantic_docs[relative_path] = {
                "zone": zone,
                "canonical_zone": canonical_zone,
                "lane": lane,
                "terms": semantic_terms,
            }
            graph_docs[relative_path] = {
                "zone": zone,
                "canonical_zone": canonical_zone,
                "lane": lane,
                "related_entities": related_entities,
            }
            metadata_docs[relative_path] = {
                "path": relative_path,
                "zone": zone,
                "canonical_zone": canonical_zone,
                "lane": lane,
                "metadata": metadata,
                "preview": preview,
            }

        self.keyword_index_path.write_text(
            json.dumps({"updated_at": _utc_now(), "documents": keyword_docs}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.semantic_index_path.write_text(
            json.dumps({"updated_at": _utc_now(), "documents": semantic_docs}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.graph_cache_path.write_text(
            json.dumps({"updated_at": _utc_now(), "documents": graph_docs}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        self.metadata_index_path.write_text(
            json.dumps({"updated_at": _utc_now(), "documents": metadata_docs}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        snapshot = HybridIndexSnapshot(
            updated_at=_utc_now(),
            document_count=len(metadata_docs),
            keyword_index_path=str(self.keyword_index_path),
            semantic_index_path=str(self.semantic_index_path),
            graph_cache_path=str(self.graph_cache_path),
            metadata_index_path=str(self.metadata_index_path),
            manifest_path=str(self.manifest_path),
        )
        self.manifest_path.write_text(json.dumps(asdict(snapshot), ensure_ascii=False, indent=2), encoding="utf-8")
        return snapshot

    def search(self, query: str, *, lane: str | None = None, top_k: int = 4) -> list[dict[str, Any]]:
        if not self.manifest_path.exists():
            self.warm()

        keyword_payload = self._load_json(self.keyword_index_path).get("documents", {})
        semantic_payload = self._load_json(self.semantic_index_path).get("documents", {})
        graph_payload = self._load_json(self.graph_cache_path).get("documents", {})
        metadata_payload = self._load_json(self.metadata_index_path).get("documents", {})

        query_tokens = set(_tokenize(query))
        query_terms = _semantic_terms(query)
        if not query_tokens and not query_terms:
            return []

        results: list[dict[str, Any]] = []
        for relative_path, metadata_doc in metadata_payload.items():
            doc_lane = str(metadata_doc.get("lane") or "")
            if lane and doc_lane != lane:
                continue

            keyword_doc = keyword_payload.get(relative_path, {})
            semantic_doc = semantic_payload.get(relative_path, {})
            graph_doc = graph_payload.get(relative_path, {})

            doc_tokens = set(keyword_doc.get("tokens", []))
            doc_terms = set(semantic_doc.get("terms", []))
            related_entities = {str(item).lower() for item in graph_doc.get("related_entities", [])}

            keyword_score = self._keyword_score(query_tokens, doc_tokens)
            semantic_score = self._semantic_score(query_terms, doc_terms)
            graph_score = self._graph_score(query_tokens, related_entities)
            combined = (keyword_score * 1.4) + (semantic_score * 1.0) + (graph_score * 0.6)
            if combined <= 0.0:
                continue

            zone = str(metadata_doc.get("zone") or "root")
            metadata = dict(metadata_doc.get("metadata", {}))
            combined *= float(self._weight_for_zone(zone))
            results.append(
                {
                    "path": relative_path,
                    "zone": zone,
                    "canonical_zone": str(metadata_doc.get("canonical_zone") or zone),
                    "lane": doc_lane,
                    "score": round(combined, 3),
                    "text": str(metadata_doc.get("preview") or ""),
                    "metadata": metadata,
                    "keyword_score": round(keyword_score, 3),
                    "semantic_score": round(semantic_score, 3),
                    "graph_score": round(graph_score, 3),
                }
            )

        results.sort(key=lambda item: item["score"], reverse=True)
        return results[: max(1, top_k)]

    def benchmark(
        self,
        queries: list[str],
        *,
        lane: str | None = None,
        state_dir: Path | None = None,
        outputs_dir: Path | None = None,
    ) -> dict[str, Any]:
        settings = get_settings()
        state_dir = Path(state_dir or settings.state_dir)
        outputs_dir = Path(outputs_dir or settings.outputs_dir)
        measurements: list[dict[str, Any]] = []
        for query in queries:
            start = perf_counter()
            hits = self.search(query, lane=lane, top_k=4)
            elapsed_ms = round((perf_counter() - start) * 1000, 3)
            measurements.append(
                {
                    "query": query,
                    "lane": lane,
                    "elapsed_ms": elapsed_ms,
                    "hit_count": len(hits),
                    "top_path": hits[0]["path"] if hits else None,
                }
            )

        average_ms = round(
            sum(item["elapsed_ms"] for item in measurements) / max(1, len(measurements)),
            3,
        )
        payload = {
            "updated_at": _utc_now(),
            "document_count": int(self._load_json(self.manifest_path).get("document_count") or 0),
            "lane": lane,
            "query_count": len(measurements),
            "average_elapsed_ms": average_ms,
            "items": measurements,
        }

        state_path = state_dir / "latest_retrieval_benchmark.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        report_path = outputs_dir / f"retrieval_latency_report_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# Retrieval Latency Report",
            "",
            f"- Updated at: `{payload['updated_at']}`",
            f"- Lane: `{lane or 'all'}`",
            f"- Query count: `{payload['query_count']}`",
            f"- Average elapsed: `{payload['average_elapsed_ms']} ms`",
            "",
        ]
        for item in measurements:
            lines.extend(
                [
                    f"## {item['query']}",
                    "",
                    f"- Elapsed: `{item['elapsed_ms']} ms`",
                    f"- Hit count: `{item['hit_count']}`",
                    f"- Top path: `{item['top_path'] or 'none'}`",
                    "",
                ]
            )
        report_path.write_text("\n".join(lines), encoding="utf-8")
        payload["state_path"] = str(state_path)
        payload["report_path"] = str(report_path)
        return payload

    def _build_preview(self, *, text: str, metadata: dict[str, Any]) -> str:
        title = str(metadata.get("title") or "").strip()
        summary = str(metadata.get("summary") or "").strip()
        if title and summary:
            return f"# {title}\n\n## Summary\n{summary}"
        if summary:
            return summary[:4000]
        return text[:4000]

    def _extract_metadata(self, path: Path, text: str) -> dict[str, Any]:
        metadata: dict[str, Any] = {"suffix": path.suffix.lower()}
        if path.suffix.lower() == ".json":
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                payload = {}
            if isinstance(payload, dict):
                title = payload.get("title") or payload.get("name")
                summary = payload.get("summary")
                related_entities = payload.get("related_entities")
                if title:
                    metadata["title"] = str(title)
                if summary:
                    metadata["summary"] = str(summary)
                if related_entities:
                    metadata["related_entities"] = related_entities
            return metadata

        title = DOC_TITLE_RE.search(text)
        related_entities = DOC_RELATED_ENTITIES_RE.search(text)
        summary = DOC_SUMMARY_RE.search(text)
        if title:
            metadata["title"] = title.group(1).strip()
        if related_entities:
            metadata["related_entities"] = related_entities.group(1).strip()
        if summary:
            metadata["summary"] = " ".join(summary.group(1).strip().split())[:500]
        return metadata

    def _related_entities(self, metadata: dict[str, Any], text: str) -> list[str]:
        value = metadata.get("related_entities")
        if isinstance(value, list):
            related = [str(item).strip() for item in value if str(item).strip()]
        elif isinstance(value, str):
            related = [item.strip() for item in value.split(",") if item.strip()]
        else:
            related = []

        if related:
            return sorted(dict.fromkeys(item.lower() for item in related))

        title = str(metadata.get("title") or "")
        seed = f"{title} {text[:320]}"
        candidates = [token for token in _tokenize(seed) if len(token) >= 5]
        return sorted(dict.fromkeys(candidates[:8]))

    def _iter_documents(self) -> list[Path]:
        allowed = set(self.config.get("allowed_extensions", [".md", ".txt", ".json"]))
        documents: list[Path] = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in allowed:
                continue
            relative = path.relative_to(self.root).as_posix()
            if relative.startswith("index/"):
                continue
            documents.append(path)
        return documents

    def _resolve_zone(self, path: Path) -> str:
        relative = path.relative_to(self.root)
        parts = relative.parts[:-1]
        if not parts:
            return "root"

        weights = self.config.get("zone_weights", {})
        candidates = [".".join(parts[:idx]) for idx in range(len(parts), 0, -1)]
        for candidate in candidates:
            if candidate in weights:
                return candidate
        if len(parts) >= 2:
            return ".".join(parts[:2])
        return parts[0]

    def _resolve_canonical_zone(self, zone: str) -> str:
        compatibility_map = (
            self.config.get("compatibility_map", {})
            if isinstance(self.config.get("compatibility_map"), dict)
            else {}
        )
        for prefix in sorted(compatibility_map, key=len, reverse=True):
            target = str(compatibility_map[prefix])
            if zone == prefix:
                return target
            if zone.startswith(prefix + "."):
                suffix = zone[len(prefix) + 1 :]
                return f"{target}.{suffix}"
        return zone

    def _resolve_lane(self, *, zone: str, canonical_zone: str) -> str:
        lane_aliases = self.config.get("lane_aliases", {}) if isinstance(self.config.get("lane_aliases"), dict) else {}
        for lane, aliases in lane_aliases.items():
            if not isinstance(aliases, list):
                continue
            for alias in sorted((str(item) for item in aliases), key=len, reverse=True):
                if canonical_zone == alias or canonical_zone.startswith(alias + "."):
                    return str(lane)
                if zone == alias or zone.startswith(alias + "."):
                    return str(lane)
        return canonical_zone.split(".", 1)[0]

    def _weight_for_zone(self, zone: str) -> float:
        weights = self.config.get("zone_weights", {}) if isinstance(self.config.get("zone_weights"), dict) else {}
        if zone in weights:
            return float(weights[zone])
        top = zone.split(".", 1)[0]
        return float(weights.get(top, 1.0))

    def _keyword_score(self, query_tokens: set[str], doc_tokens: set[str]) -> float:
        if not query_tokens or not doc_tokens:
            return 0.0
        return len(query_tokens.intersection(doc_tokens)) / max(1, len(query_tokens))

    def _semantic_score(self, query_terms: set[str], doc_terms: set[str]) -> float:
        if not query_terms or not doc_terms:
            return 0.0
        overlap = len(query_terms.intersection(doc_terms))
        union = len(query_terms.union(doc_terms))
        return overlap / max(1, union)

    def _graph_score(self, query_tokens: set[str], related_entities: set[str]) -> float:
        if not query_tokens or not related_entities:
            return 0.0
        return len(query_tokens.intersection(related_entities)) / max(1, min(len(query_tokens), len(related_entities)))

    def _load_config(self) -> dict[str, Any]:
        default = {
            "allowed_extensions": [".md", ".txt", ".json"],
            "zone_weights": {},
            "lane_aliases": {},
            "compatibility_map": {},
        }
        if not self.config_path.exists():
            return default

        try:
            payload = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return default

        merged = dict(default)
        merged.update(payload)
        return merged

    def _load_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}


def _semantic_terms(text: str) -> set[str]:
    tokens = _tokenize(text)
    if len(tokens) <= 1:
        return set(tokens)
    terms = set(tokens)
    for index in range(len(tokens) - 1):
        terms.add(f"{tokens[index]} {tokens[index + 1]}")
    return terms


def _read_text(path: Path) -> str:
    if path.suffix.lower() == ".json":
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        return json.dumps(payload, ensure_ascii=False)
    return path.read_text(encoding="utf-8", errors="replace")


def _tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in TOKEN_RE.finditer(text)]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
