from __future__ import annotations

import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote_plus, urljoin, urlparse

import httpx

from ecosystem.config import get_settings
from ecosystem.research.source_registry import SourceSpec, get_source_spec, list_sources


class ArXivCrawler:
    """Fetcher for ArXiv papers relevant to AI, Machine Learning, and NLP."""

    BASE_URL = "http://export.arxiv.org/api/query?"

    def __init__(
        self,
        *,
        timeout_seconds: int = 12,
        user_agent: str = "JARVIS/knowledge-harvester",
        trust_env_proxy: bool = False,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.trust_env_proxy = trust_env_proxy

    def fetch_latest_papers(self, query: str = "cat:cs.AI AND abs:agent", max_results: int = 10) -> list[dict[str, Any]]:
        encoded_query = quote_plus(query)
        url = (
            f"{self.BASE_URL}search_query={encoded_query}"
            f"&start=0&max_results={max_results}&sortBy=submittedDate&sortOrder=descending"
        )

        try:
            content = self._fetch_text(url)
            root = ET.fromstring(content)
            papers = []

            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall("atom:entry", ns):
                papers.append(
                    {
                        "title": _clean_text(entry.findtext("atom:title", default="", namespaces=ns)),
                        "summary": _clean_text(entry.findtext("atom:summary", default="", namespaces=ns)),
                        "published": entry.findtext("atom:published", default="", namespaces=ns),
                        "url": entry.findtext("atom:id", default="", namespaces=ns),
                        "authors": [
                            _clean_text(author.findtext("atom:name", default="", namespaces=ns))
                            for author in entry.findall("atom:author", ns)
                            if _clean_text(author.findtext("atom:name", default="", namespaces=ns))
                        ],
                        "source_id": "arxiv",
                    }
                )
            return papers
        except Exception as exc:
            return [{"error": str(exc), "source_id": "arxiv"}]

    def _fetch_text(self, url: str) -> str:
        with httpx.Client(
            timeout=self.timeout_seconds,
            follow_redirects=True,
            trust_env=self.trust_env_proxy,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
            },
        ) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.text


class _AnchorCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._current_href: str | None = None
        self._current_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "a":
            return
        self._current_href = dict(attrs).get("href")
        self._current_chunks = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or self._current_href is None:
            return
        text = _clean_text(" ".join(self._current_chunks))
        self.links.append((self._current_href, text))
        self._current_href = None
        self._current_chunks = []


class LiveSignalCrawler:
    def __init__(
        self,
        *,
        timeout_seconds: int = 12,
        user_agent: str = "JARVIS/knowledge-harvester",
        trust_env_proxy: bool | None = None,
    ) -> None:
        settings = get_settings()
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
        self.trust_env_proxy = settings.research_trust_env_proxy if trust_env_proxy is None else trust_env_proxy
        self.arxiv = ArXivCrawler(
            timeout_seconds=timeout_seconds,
            user_agent=user_agent,
            trust_env_proxy=self.trust_env_proxy,
        )

    def fetch_latest_signals(
        self,
        goals: list[str],
        *,
        max_results_per_source: int = 3,
        source_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for source in self._sources(source_ids):
            try:
                fetched = self.fetch_source(source, goals, max_results=max_results_per_source)
            except Exception as exc:
                fetched = [{"error": str(exc), "source_id": source.source_id}]
            for item in fetched:
                if item.get("error"):
                    continue
                items.append(item)
        return items

    def fetch_source(self, source: SourceSpec, goals: list[str], *, max_results: int = 3) -> list[dict[str, Any]]:
        if source.collection_mode == "arxiv_api":
            query = self._query_for_goals(goals)
            return self.arxiv.fetch_latest_papers(query=query, max_results=max_results)
        if source.collection_mode == "rss_atom":
            return self._fetch_feed(source, max_results=max_results)
        if source.collection_mode == "html_index":
            return self._fetch_html_index(source, goals, max_results=max_results)
        return []

    def _fetch_feed(self, source: SourceSpec, *, max_results: int) -> list[dict[str, Any]]:
        if not source.feed_url:
            return []
        root = ET.fromstring(self._fetch_text(source.feed_url))
        items: list[dict[str, Any]] = []
        rss_items = root.findall("./channel/item")
        if rss_items:
            for entry in rss_items[:max_results]:
                items.append(
                    self._normalized_item(
                        source,
                        title=entry.findtext("title", default=""),
                        summary=entry.findtext("description", default=""),
                        published=entry.findtext("pubDate", default=""),
                        url=entry.findtext("link", default=""),
                    )
                )
            return [item for item in items if item["url"]]

        ns = {"atom": "http://www.w3.org/2005/Atom"}
        atom_items = root.findall("atom:entry", ns)
        for entry in atom_items[:max_results]:
            url = ""
            for link in entry.findall("atom:link", ns):
                rel = link.attrib.get("rel", "alternate")
                if rel == "alternate":
                    url = link.attrib.get("href", "")
                    break
            items.append(
                self._normalized_item(
                    source,
                    title=entry.findtext("atom:title", default="", namespaces=ns),
                    summary=entry.findtext("atom:summary", default="", namespaces=ns),
                    published=entry.findtext("atom:updated", default="", namespaces=ns),
                    url=url,
                )
            )
        return [item for item in items if item["url"]]

    def _fetch_html_index(self, source: SourceSpec, goals: list[str], *, max_results: int) -> list[dict[str, Any]]:
        parser = _AnchorCollector()
        parser.feed(self._fetch_text(source.entrypoint_url))
        tokens = {token.lower() for goal in goals for token in _tokenize(goal)}
        selected: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for href, text in parser.links:
            absolute_url = urljoin(source.entrypoint_url, href)
            if not self._accept_html_link(source, absolute_url, text):
                continue
            haystack = f"{text} {absolute_url}".lower()
            if tokens and source.source_type not in {"spec", "docs"} and not any(token in haystack for token in tokens):
                continue
            if absolute_url in seen_urls:
                continue
            seen_urls.add(absolute_url)
            selected.append(
                self._normalized_item(
                    source,
                    title=text,
                    summary=f"Live signal harvested from {source.label}.",
                    published="",
                    url=absolute_url,
                )
            )
            if len(selected) >= max_results:
                break
        return selected

    def _accept_html_link(self, source: SourceSpec, absolute_url: str, text: str) -> bool:
        if not text or len(text) < 14 or len(text) > 220:
            return False
        normalized_text = text.lower().strip()
        if (
            "cookie" in normalized_text
            or "privacy" in normalized_text
            or "subscribe" in normalized_text
            or normalized_text.startswith("skip to main")
        ):
            return False
        parsed = urlparse(absolute_url)
        if not parsed.scheme.startswith("http"):
            return False
        source_entry = urlparse(source.entrypoint_url)
        if parsed.fragment and parsed.path.rstrip("/") == source_entry.path.rstrip("/"):
            return False
        if source.domains and not any(
            parsed.netloc == domain or parsed.netloc.endswith(f".{domain}") for domain in source.domains
        ):
            return False
        if source.link_prefixes and not any(parsed.path.startswith(prefix) for prefix in source.link_prefixes):
            return False
        if parsed.path in {"", "/"}:
            return False
        return True

    def _normalized_item(
        self,
        source: SourceSpec,
        *,
        title: str,
        summary: str,
        published: str,
        url: str,
    ) -> dict[str, Any]:
        return {
            "title": _clean_text(title),
            "summary": _clean_text(summary),
            "published": str(published or ""),
            "url": str(url or ""),
            "authors": [],
            "source_id": source.source_id,
        }

    def _fetch_text(self, url: str) -> str:
        with httpx.Client(
            timeout=self.timeout_seconds,
            follow_redirects=True,
            trust_env=self.trust_env_proxy,
            headers={
                "User-Agent": self.user_agent,
                "Accept": "text/html,application/xhtml+xml,application/xml,text/xml;q=0.9,*/*;q=0.8",
            },
        ) as client:
            response = client.get(url)
            response.raise_for_status()
            return response.text

    def _query_for_goals(self, goals: list[str]) -> str:
        normalized = " ".join(goal.lower() for goal in goals)
        if "agent" in normalized or "ai" in normalized:
            return "cat:cs.AI OR cat:cs.LG OR cat:cs.CL"
        return "cat:cs.AI AND abs:agent"

    def _sources(self, source_ids: list[str] | None) -> list[SourceSpec]:
        if not source_ids:
            return list(list_sources())
        return [get_source_spec(source_id) for source_id in source_ids if get_source_spec(source_id).source_id != "unknown"]


def _clean_text(text: str) -> str:
    return " ".join(str(text or "").replace("\n", " ").split())


def _tokenize(text: str) -> list[str]:
    return [part.strip(".,:;()[]{}<>/\\\"'").lower() for part in str(text or "").split() if part.strip()]
