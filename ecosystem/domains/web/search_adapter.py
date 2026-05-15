"""Web search adapter for finding new information from reliable sources."""

from __future__ import annotations

from typing import Any

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest, ToolAdapterRuntime


class WebSearchAdapter(ToolAdapterRuntime):
    """Search the web for latest news and information from reliable sources."""

    SEARCH_ENGINES = {
        "google": "https://www.google.com/search?q={query}",
        "news": "https://news.google.com/search?q={query}",
        "duckduckgo": "https://duckduckgo.com/html/?q={query}",
    }

    NEWS_SOURCES = {
        "vnexpress": "https://vnexpress.net/search?q={query}",
        "thanhnien": "https://thanhnien.vn/search?q={query}",
        "bbc": "https://www.bbc.com/search?q={query}",
        "techcrunch": "https://techcrunch.com/search/?q={query}",
        "cnet": "https://www.cnet.com/search/?query={query}",
    }

    def __init__(
        self,
        *,
        timeout_seconds: int = 15,
        user_agent: str = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        ),
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.user_agent = user_agent
    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        """Preview search request."""
        action = str(request.action or "").strip().lower()
        if action not in {"search_news", "search_web", "search_source"}:
            raise ValueError(f"Unsupported search action: {action}")

        query = str(request.target or "").strip()
        if not query:
            raise ValueError("Search query is required")

        parameters = dict(request.parameters or {})
        return {
            "adapter_name": "web_search",
            "action": action,
            "query": query,
            "source": str(parameters.get("source") or "google").strip(),
        }

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        """Execute search request."""
        action = str(request.action or "").strip().lower()
        query = str(request.target or "").strip()
        source = str((request.parameters or {}).get("source") or "google").strip()

        if action == "search_news":
            return self._search_news(query, source)
        if action == "search_web":
            return self._search_web(query, source)
        if action == "search_source":
            return self._search_source(query, source)
        return {
            "status": "failed",
            "detail": f"Unknown search action: {action}",
            "failure_category": "invalid_request",
            "evidence": {"query": query, "action": action},
        }

    def _search_news(self, query: str, source: str = "news") -> dict[str, Any]:
        """Search news about a topic."""
        try:
            results = {
                "query": query,
                "action": "search_news",
                "source": source,
                "sources_available": list(self.NEWS_SOURCES.keys()),
                "search_urls": {name: url.format(query=query.replace(" ", "+")) for name, url in self.NEWS_SOURCES.items()},
                "primary_url": self.NEWS_SOURCES.get(source, self.NEWS_SOURCES["vnexpress"]).format(query=query.replace(" ", "+")),
                "advisory": f"Prepared reputable news search URLs for '{query}'.",
            }
            return {
                "status": "completed",
                "detail": f"News search prepared for '{query}'.",
                "evidence": results,
            }
        except Exception as e:
            return {
                "status": "failed",
                "detail": str(e),
                "failure_category": "external_service",
                "evidence": {"query": query, "action": "search_news"},
            }

    def _search_web(self, query: str, source: str = "google") -> dict[str, Any]:
        """Search the web for information."""
        try:
            results = {
                "query": query,
                "action": "search_web",
                "source": source,
                "sources_available": list(self.SEARCH_ENGINES.keys()),
                "search_urls": {name: url.format(query=query.replace(" ", "+")) for name, url in self.SEARCH_ENGINES.items()},
                "primary_url": self.SEARCH_ENGINES.get(source, self.SEARCH_ENGINES["google"]).format(query=query.replace(" ", "+")),
                "advisory": f"Prepared web search URLs for '{query}'.",
            }
            return {
                "status": "completed",
                "detail": f"Web search prepared for '{query}'.",
                "evidence": results,
            }
        except Exception as e:
            return {
                "status": "failed",
                "detail": str(e),
                "failure_category": "external_service",
                "evidence": {"query": query, "action": "search_web"},
            }

    def _search_source(self, query: str, source: str) -> dict[str, Any]:
        """Search a specific news source."""
        if source not in self.NEWS_SOURCES:
            available = ", ".join(self.NEWS_SOURCES.keys())
            return {
                "status": "failed",
                "detail": f"Unknown source: {source}. Available: {available}",
                "failure_category": "invalid_request",
                "evidence": {"query": query, "source": source},
            }

        try:
            search_url = self.NEWS_SOURCES[source].format(query=query.replace(" ", "+"))
            return {
                "status": "completed",
                "detail": f"Source search prepared on {source} for '{query}'.",
                "evidence": {
                    "query": query,
                    "action": "search_source",
                    "source": source,
                    "search_url": search_url,
                    "advisory": f"Searching '{source}' for '{query}'.",
                },
            }
        except Exception as e:
            return {
                "status": "failed",
                "detail": str(e),
                "failure_category": "external_service",
                "evidence": {"query": query, "source": source},
            }
