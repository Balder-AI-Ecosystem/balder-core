from __future__ import annotations

import re
from typing import Any


def pick_article_url(news_items: list[Any]) -> str:
    for item in news_items:
        if isinstance(item, (list, tuple)) and item:
            candidate = str(item[0] or "").strip()
            if candidate.startswith(("http://", "https://")):
                return candidate
        elif isinstance(item, dict):
            candidate = str(item.get("url") or "").strip()
            if candidate.startswith(("http://", "https://")):
                return candidate
        elif isinstance(item, str):
            candidate = str(item).strip()
            if candidate.startswith(("http://", "https://")):
                return candidate
    return ""


def pick_article_candidates(news_items: list[Any], *, limit: int = 3) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    for item in news_items:
        article_url = ""
        article_title = ""
        if isinstance(item, (list, tuple)) and item:
            article_url = str(item[0] or "").strip()
            if len(item) > 1:
                article_title = str(item[1] or "").strip()
        elif isinstance(item, dict):
            article_url = str(item.get("url") or "").strip()
            article_title = str(item.get("title") or item.get("headline") or "").strip()
        elif isinstance(item, str):
            article_url = str(item).strip()
        if not article_url.startswith(("http://", "https://")):
            continue
        if article_url in seen_urls:
            continue
        seen_urls.add(article_url)
        candidates.append((article_url, article_title))
        if len(candidates) >= limit:
            break
    return candidates


def truncate_text(text: str, *, max_chars: int) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= max_chars:
        return clean
    clipped = clean[: max_chars - 3].rstrip(" ,;:-")
    return f"{clipped}..."


def article_excerpt(text: str, *, max_chars: int = 220) -> str:
    clean = " ".join(str(text or "").split())
    if not clean:
        return ""
    sentence_match = re.match(r"(.{40,220}?[.!?])(?:\s|$)", clean)
    if sentence_match:
        return truncate_text(sentence_match.group(1), max_chars=max_chars)
    return truncate_text(clean, max_chars=max_chars)


def build_fast_news_digest(
    *,
    query: str,
    extracted_articles: list[dict[str, str]],
    news_items: list[Any],
) -> str:
    lines: list[str] = []
    if query:
        lines.append(f"Tin mới cho chủ đề {query}:")
    else:
        lines.append("Hôm nay có vài tin mới nổi bật:")

    digest_items: list[tuple[str, str, str]] = []
    for article in extracted_articles[:3]:
        title = str(article.get("title") or "").strip() or "Tin nổi bật"
        excerpt = article_excerpt(str(article.get("content") or ""))
        url = str(article.get("url") or "").strip()
        digest_items.append((title, excerpt, url))

    if not digest_items:
        for index, item in enumerate(news_items[:3], start=1):
            if isinstance(item, (list, tuple)) and item:
                url = str(item[0] or "").strip()
                title = str(item[1] or f"Tin {index}").strip() if len(item) > 1 else f"Tin {index}"
            elif isinstance(item, dict):
                url = str(item.get("url") or "").strip()
                title = str(item.get("title") or item.get("headline") or f"Tin {index}").strip()
            else:
                url = ""
                title = str(item or f"Tin {index}").strip()
            digest_items.append((title, "Đã phát hiện bài viết liên quan từ nguồn tin đã crawl.", url))

    for index, (title, excerpt, url) in enumerate(digest_items[:3], start=1):
        line = f"{index}. {title}"
        if excerpt:
            line += f": {excerpt}"
        if url:
            line += f"\n   Nguồn: {url}"
        lines.append(line)

    if len(digest_items) >= 2:
        lines.append("Tôi đang tóm tắt trực tiếp từ các bài đã crawl, nên câu trả lời này ưu tiên tốc độ và bám sát nguồn.")
    return "\n\n".join(lines)