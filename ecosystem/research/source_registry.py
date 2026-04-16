from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


@dataclass(frozen=True)
class SourceSpec:
    source_id: str
    label: str
    source_type: str
    trust_score: float
    domains: tuple[str, ...]
    collection_mode: str
    entrypoint_url: str
    feed_url: str | None = None
    link_prefixes: tuple[str, ...] = tuple()
    cadence: str = "daily"
    requires_triage: bool = False
    notes: str = ""


DEFAULT_SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec(
        "arxiv",
        "arXiv",
        "paper",
        0.78,
        ("arxiv.org", "export.arxiv.org"),
        "arxiv_api",
        "https://arxiv.org",
        notes="Fastest broad research sensor, but papers still require synthesis and validation.",
    ),
    SourceSpec(
        "openai_news",
        "OpenAI News",
        "official_blog",
        0.97,
        ("openai.com",),
        "rss_atom",
        "https://openai.com/news/",
        feed_url="https://openai.com/news/rss.xml",
        link_prefixes=("/news/", "/index/"),
        notes="High-trust product, model, and API release stream.",
    ),
    SourceSpec(
        "anthropic_research",
        "Anthropic Research",
        "official_research",
        0.96,
        ("anthropic.com",),
        "html_index",
        "https://www.anthropic.com/research",
        link_prefixes=("/research", "/news"),
        notes="High-signal frontier research and agent eval material.",
    ),
    SourceSpec(
        "google_developers",
        "Google Developers",
        "official_blog",
        0.94,
        ("developers.googleblog.com", "developers.google.com"),
        "html_index",
        "https://developers.googleblog.com/en/",
        link_prefixes=("/en/",),
        notes="Useful for agent interoperability, Gemini, APIs, and ecosystem standards.",
    ),
    SourceSpec(
        "deepmind",
        "Google DeepMind",
        "official_research",
        0.95,
        ("deepmind.google",),
        "html_index",
        "https://deepmind.google/discover/blog/",
        link_prefixes=("/discover/blog/",),
        notes="Frontier architecture, reasoning, and science-facing updates.",
    ),
    SourceSpec(
        "meta_ai",
        "Meta AI",
        "official_research",
        0.91,
        ("ai.meta.com",),
        "html_index",
        "https://ai.meta.com/blog/",
        link_prefixes=("/blog/",),
        notes="Open-model ecosystem, Llama, and efficiency-focused releases.",
    ),
    SourceSpec(
        "huggingface_blog",
        "Hugging Face Blog",
        "community_official",
        0.83,
        ("huggingface.co",),
        "html_index",
        "https://huggingface.co/blog",
        link_prefixes=("/blog/",),
        requires_triage=True,
        notes="High volume. Team posts are useful, but community posts require stronger filtering.",
    ),
    SourceSpec(
        "mcp",
        "Model Context Protocol",
        "spec",
        0.99,
        ("modelcontextprotocol.io",),
        "html_index",
        "https://modelcontextprotocol.io/specification",
        link_prefixes=("/specification",),
        notes="Protocol changes affect tool interoperability and agent architecture.",
    ),
    SourceSpec(
        "vllm",
        "vLLM",
        "docs",
        0.92,
        ("docs.vllm.ai", "vllm.ai"),
        "html_index",
        "https://docs.vllm.ai/en/latest/",
        link_prefixes=("/en/latest/",),
        notes="Serving optimization, prefix cache, and speculative decoding references.",
    ),
    SourceSpec(
        "ollama",
        "Ollama",
        "official_blog",
        0.88,
        ("ollama.com",),
        "html_index",
        "https://ollama.com/blog",
        link_prefixes=("/blog/",),
        notes="Local runtime and deployment changes affecting JARVIS local serving.",
    ),
    SourceSpec(
        "nvidia",
        "NVIDIA",
        "official_blog",
        0.91,
        ("nvidia.com", "nvidianews.nvidia.com"),
        "html_index",
        "https://nvidianews.nvidia.com/news",
        link_prefixes=("/news/",),
        notes="Hardware/platform changes for compute ceilings and agent deployment.",
    ),
)
UNKNOWN_SOURCE = SourceSpec("unknown", "Unknown", "unknown", 0.40, tuple(), "unknown", "", notes="Unclassified source")


def infer_source_spec(url: str) -> SourceSpec:
    host = urlparse(url or "").netloc.lower()
    for source in DEFAULT_SOURCES:
        if any(host == domain or host.endswith(f".{domain}") for domain in source.domains):
            return source
    return UNKNOWN_SOURCE


def get_source_spec(source_id: str) -> SourceSpec:
    for source in DEFAULT_SOURCES:
        if source.source_id == source_id:
            return source
    return UNKNOWN_SOURCE


def list_sources(*, include_unknown: bool = False) -> tuple[SourceSpec, ...]:
    if include_unknown:
        return DEFAULT_SOURCES + (UNKNOWN_SOURCE,)
    return DEFAULT_SOURCES


def write_source_registry(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "items": [
            {
                "source_id": item.source_id,
                "label": item.label,
                "source_type": item.source_type,
                "trust_score": item.trust_score,
                "domains": list(item.domains),
                "collection_mode": item.collection_mode,
                "entrypoint_url": item.entrypoint_url,
                "feed_url": item.feed_url,
                "link_prefixes": list(item.link_prefixes),
                "cadence": item.cadence,
                "requires_triage": item.requires_triage,
                "notes": item.notes,
            }
            for item in DEFAULT_SOURCES
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)
