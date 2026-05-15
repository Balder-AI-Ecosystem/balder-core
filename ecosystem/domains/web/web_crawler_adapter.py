"""Web crawler adapter for extracting and analyzing content from URLs."""

from __future__ import annotations

import httpx
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest, ToolAdapterRuntime


class _ContentExtractor(HTMLParser):
    """Extract text and meta content from HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.text: list[str] = []
        self.links: list[tuple[str, str]] = []
        self.headings: list[str] = []
        self._current_link: str | None = None
        self._current_link_text: list[str] = []
        self._skip_tags = {"script", "style", "meta", "noscript"}
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._skip_tags:
            self._skip = True
        if tag == "a":
            self._current_link = dict(attrs).get("href")
            self._current_link_text = []
        elif tag in {"h1", "h2", "h3", "h4"}:
            pass

    def handle_endtag(self, tag: str) -> None:
        if tag in self._skip_tags:
            self._skip = False
        if tag == "a" and self._current_link:
            text = " ".join(self._current_link_text).strip()
            if text:
                self.links.append((self._current_link, text))
            self._current_link = None
            self._current_link_text = []
        elif tag in {"h1", "h2", "h3", "h4"}:
            pass

    def handle_data(self, data: str) -> None:
        if not self._skip:
            clean = " ".join(data.strip().split())
            if clean:
                if self._current_link:
                    self._current_link_text.append(clean)
                else:
                    self.text.append(clean)


class WebCrawlerAdapter(ToolAdapterRuntime):
    """Crawl and extract content from web pages."""

    def __init__(
        self,
        *,
        timeout_seconds: int = 15,
        max_content_length: int = 50000,
        user_agent: str = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_content_length = max_content_length
        self.user_agent = user_agent

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        """Preview crawler request."""
        action = str(request.action or "").strip().lower()
        if action not in {"crawl_url", "crawl_for_news", "extract_content"}:
            raise ValueError(f"Unsupported crawler action: {action}")
        
        url = str(request.target or "").strip()
        if not url:
            raise ValueError("URL is required")
        
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"

        return {
            "adapter_name": "web_crawler",
            "action": action,
            "url": url,
            "status": "preview",
        }

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        """Execute crawler request."""
        action = str(request.action or "").strip().lower()
        url = str(request.target or "").strip()

        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"

        if action == "crawl_url":
            return self._crawl_url(url)
        if action == "crawl_for_news":
            return self._crawl_for_news(url)
        if action == "extract_content":
            return self._extract_content(url)
        return {
            "status": "failed",
            "detail": f"Unknown crawler action: {action}",
            "failure_category": "invalid_request",
            "evidence": {"url": url, "action": action},
        }

    def _crawl_url(self, url: str) -> dict[str, Any]:
        """Crawl a URL and extract its content."""
        try:
            content = self._fetch_html(url)
            if not content:
                return {
                    "status": "failed",
                    "detail": "Failed to fetch URL",
                    "failure_category": "external_service",
                    "evidence": {"url": url, "action": "crawl_url"},
                }

            parser = _ContentExtractor()
            parser.feed(content)

            text_content = " ".join(parser.text[:self.max_content_length // 50])  # Limit chunks
            text_content = text_content[:self.max_content_length]

            return {
                "status": "completed",
                "detail": f"Crawled URL: {url}",
                "evidence": {
                    "action": "crawl_url",
                    "url": url,
                    "content": text_content,
                    "links_found": len(parser.links),
                    "links_sample": parser.links[:10],
                    "advisory": f"Extracted {len(text_content)} characters from {url}",
                },
            }
        except Exception as e:
            return {
                "status": "failed",
                "detail": str(e),
                "failure_category": "external_service",
                "evidence": {"url": url, "action": "crawl_url"},
            }

    def _crawl_for_news(self, url: str) -> dict[str, Any]:
        """Crawl a news source for latest articles."""
        try:
            content = self._fetch_html(url)
            if not content:
                return {
                    "status": "failed",
                    "detail": "Failed to fetch news source",
                    "failure_category": "external_service",
                    "evidence": {"url": url, "action": "crawl_for_news"},
                }

            parser = _ContentExtractor()
            parser.feed(content)

            normalized_links = self._normalize_links(url, parser.links)
            relevant_links = [
                (link_url, link_text)
                for link_url, link_text in normalized_links
                if self._looks_like_article_link(base_url=url, link_url=link_url, link_text=link_text)
            ]
            headlines = self._extract_headlines(parser.text, relevant_links)

            return {
                "status": "completed",
                "detail": f"Crawled news source: {url}",
                "evidence": {
                    "action": "crawl_for_news",
                    "url": url,
                    "headlines": headlines,
                    "news_articles": relevant_links[:10],
                    "total_links": len(parser.links),
                    "advisory": f"Found {len(relevant_links[:10])} potential news items from {url}",
                },
            }
        except Exception as e:
            return {
                "status": "failed",
                "detail": str(e),
                "failure_category": "external_service",
                "evidence": {"url": url, "action": "crawl_for_news"},
            }

    def _extract_content(self, url: str) -> dict[str, Any]:
        """Extract main content from a URL."""
        try:
            content = self._fetch_html(url)
            if not content:
                return {
                    "status": "failed",
                    "detail": "Failed to fetch URL",
                    "failure_category": "external_service",
                    "evidence": {"url": url, "action": "extract_content"},
                }

            parser = _ContentExtractor()
            parser.feed(content)

            main_content = " ".join(parser.text[:100])
            main_content = main_content[:self.max_content_length]

            return {
                "status": "completed",
                "detail": f"Extracted content from: {url}",
                "evidence": {
                    "action": "extract_content",
                    "url": url,
                    "main_content": main_content,
                    "metadata": {
                        "text_segments": len(parser.text),
                        "links_found": len(parser.links),
                    },
                    "advisory": f"Extracted main content from {url}",
                },
            }
        except Exception as e:
            return {
                "status": "failed",
                "detail": str(e),
                "failure_category": "external_service",
                "evidence": {"url": url, "action": "extract_content"},
            }

    def _fetch_html(self, url: str) -> str | None:
        """Fetch HTML content from URL."""
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": self.user_agent},
            ) as client:
                response = client.get(url)
                response.raise_for_status()
                return response.text
        except Exception:
            return None

    def _normalize_links(self, base_url: str, links: list[tuple[str, str]]) -> list[tuple[str, str]]:
        normalized: list[tuple[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for href, text in links:
            clean_href = str(href or "").strip()
            clean_text = " ".join(str(text or "").split())
            if not clean_href or not clean_text:
                continue
            if clean_href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            normalized_href = urljoin(base_url, clean_href)
            parsed = urlparse(normalized_href)
            if parsed.scheme not in {"http", "https"}:
                continue
            key = (normalized_href, clean_text)
            if key in seen:
                continue
            seen.add(key)
            normalized.append(key)
        return normalized

    def _extract_headlines(self, text_segments: list[str], article_links: list[tuple[str, str]]) -> list[str]:
        headlines: list[str] = []
        seen: set[str] = set()
        for _, link_text in article_links:
            if self._is_generic_navigation_text(link_text):
                continue
            if link_text not in seen:
                seen.add(link_text)
                headlines.append(link_text)
            if len(headlines) >= 12:
                return headlines
        for segment in text_segments:
            clean_segment = " ".join(str(segment or "").split())
            if len(clean_segment) < 24 or self._is_generic_navigation_text(clean_segment):
                continue
            if clean_segment not in seen:
                seen.add(clean_segment)
                headlines.append(clean_segment)
            if len(headlines) >= 12:
                break
        return headlines

    def _looks_like_article_link(self, *, base_url: str, link_url: str, link_text: str) -> bool:
        clean_text = " ".join(str(link_text or "").split())
        if len(clean_text) < 18 or self._is_generic_navigation_text(clean_text):
            return False
        parsed_base = urlparse(base_url)
        parsed_link = urlparse(link_url)
        path = str(parsed_link.path or "").lower()
        query = str(parsed_link.query or "").lower()
        base_host = str(parsed_base.netloc or "").lower()
        link_host = str(parsed_link.netloc or "").lower()
        article_markers = (
            "/article",
            "/articles",
            "/story",
            "/stories",
            "/news",
            "/202",
            "/20",
            "read/",
        )
        if any(marker in path for marker in article_markers):
            return True
        if any(marker in query for marker in ("article", "story", "news", "url=")):
            return True
        if base_host.startswith("news.google.") and path.startswith("/articles"):
            return True
        if link_host and link_host != base_host and not link_host.endswith("google.com"):
            return True
        return len(clean_text.split()) >= 5

    def _is_generic_navigation_text(self, text: str) -> bool:
        normalized = " ".join(str(text or "").strip().lower().split())
        if not normalized:
            return True
        generic_phrases = {
            "help",
            "privacy",
            "terms",
            "about",
            "feedback",
            "sign in",
            "login",
            "menu",
            "close",
            "open",
            "search",
            "news",
            "home",
            "latest",
            "next",
            "previous",
            "newsletter",
            "newsletters",
        }
        return normalized in generic_phrases
