import json
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.research.crawlers import LiveSignalCrawler
from ecosystem.research.source_registry import get_source_spec, write_source_registry


class StubLiveSignalCrawler(LiveSignalCrawler):
    def __init__(self, payloads: dict[str, str]) -> None:
        super().__init__(timeout_seconds=1)
        self.payloads = payloads

    def _fetch_text(self, url: str) -> str:
        return self.payloads[url]


class ResearchSourceTests(unittest.TestCase):
    def test_write_source_registry_contains_key_official_sources(self) -> None:
        settings = get_settings()
        path = settings.tmp_dir / f"source_registry_test_{uuid.uuid4().hex}.json"
        output = write_source_registry(path)
        payload = json.loads(path.read_text(encoding="utf-8"))
        source_ids = {item["source_id"] for item in payload["items"]}

        self.assertEqual(str(path), output)
        self.assertIn("openai_news", source_ids)
        self.assertIn("anthropic_research", source_ids)
        self.assertIn("mcp", source_ids)

    def test_live_signal_crawler_parses_rss_feed(self) -> None:
        source = get_source_spec("openai_news")
        crawler = StubLiveSignalCrawler(
            {
                source.feed_url: """<?xml version="1.0"?>
<rss version="2.0">
  <channel>
    <item>
      <title>GPT update</title>
      <description>Model release notes</description>
      <link>https://openai.com/news/gpt-update</link>
      <pubDate>Sun, 05 Apr 2026 08:00:00 GMT</pubDate>
    </item>
  </channel>
</rss>""",
            }
        )

        items = crawler.fetch_source(source, ["AI"], max_results=2)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source_id"], "openai_news")
        self.assertEqual(items[0]["title"], "GPT update")

    def test_live_signal_crawler_parses_html_index(self) -> None:
        source = get_source_spec("anthropic_research")
        crawler = StubLiveSignalCrawler(
            {
                source.entrypoint_url: """
<html>
  <body>
    <a href="/research/agent-evals">Agent evals for frontier systems</a>
    <a href="/privacy">Privacy</a>
    <a href="/research/safety-scaling">Safety scaling in large models</a>
  </body>
</html>""",
            }
        )

        items = crawler.fetch_source(source, ["agent"], max_results=3)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://www.anthropic.com/research/agent-evals")
        self.assertEqual(items[0]["source_id"], "anthropic_research")

    def test_vllm_source_uses_versioned_docs_entrypoint(self) -> None:
        source = get_source_spec("vllm")
        crawler = StubLiveSignalCrawler(
            {
                source.entrypoint_url: """
<html>
  <body>
    <a href="getting_started/quickstart.html">Quickstart for vLLM serving</a>
    <a href="/">Project home</a>
    <a href="/en/stable/">Stable docs</a>
  </body>
</html>""",
            }
        )

        items = crawler.fetch_source(source, ["AI"], max_results=3)
        self.assertEqual(source.entrypoint_url, "https://docs.vllm.ai/en/latest/")
        self.assertEqual(source.link_prefixes, ("/en/latest/",))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://docs.vllm.ai/en/latest/getting_started/quickstart.html")
        self.assertEqual(items[0]["source_id"], "vllm")


if __name__ == "__main__":
    unittest.main()
