from __future__ import annotations

from typing import Any

from ecosystem.kernel.intent import IntentDecision


async def handle_navigation_read_stage(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    client,
    models: dict[str, str],
    format_model_error,
    navigation_read_request,
    event_emitter,
    should_prefer_browser_session,
    execute_browser_fetch_async,
    execute_browser_session_tool_action_async,
    build_navigation_browser_session_request,
    format_navigation_browser_session_response,
    format_navigation_fetch_response,
    build_navigation_browser_session_analysis_prompt,
    build_navigation_analysis_prompt,
    navigation_temporal_detail,
    finalize_short_circuit_turn,
    web_surface_metadata,
    trace_span,
):
    emit_event = event_emitter
    navigation_tool_result: dict[str, Any] | None = None
    browser_session_result: dict[str, Any] | None = None
    prefer_browser_session = should_prefer_browser_session(navigation_read_request)
    target = str(getattr(navigation_read_request, "target", None) or "").strip()

    def _should_try_browser_session_fallback() -> bool:
        open_strategy = str(getattr(navigation_read_request, "open_strategy", "") or "").strip().lower()
        target_mode = str(getattr(navigation_read_request, "target_mode", "") or "").strip().lower()
        if open_strategy == "browser_fetch" and target_mode == "target":
            return False
        return True

    async def _safe_browser_fetch() -> dict[str, Any]:
        try:
            return await execute_browser_fetch_async(
                target,
                session_id=session_id,
                execution_module=execution_module,
            )
        except Exception as exc:
            detail = format_model_error(exc)
            emit_event("error", {"message": detail, "step": "NAVIGATION_FETCH"})
            return {"status": "failed", "detail": detail, "output": {"evidence": {}}}

    async def _safe_browser_session() -> dict[str, Any]:
        try:
            return await execute_browser_session_tool_action_async(
                build_navigation_browser_session_request(navigation_read_request),
                session_id=session_id,
                execution_module=execution_module,
            )
        except Exception as exc:
            detail = format_model_error(exc)
            emit_event("error", {"message": detail, "step": "NAVIGATION_BROWSER_SESSION"})
            return {"status": "failed", "detail": detail, "output": {"evidence": {}}}

    if prefer_browser_session:
        with trace_span("navigation_browser_session", label="Navigation Browser Session"):
            emit_event(
                "progress",
                {
                    "step": "NAVIGATION_BROWSER_SESSION",
                    "message": f"Observing navigation target in browser session: {navigation_read_request.title}",
                },
            )
            browser_session_result = await _safe_browser_session()
        if str(browser_session_result.get("status") or "").strip() != "completed":
            with trace_span("navigation_fetch", label="Navigation Fetch"):
                emit_event(
                    "progress",
                    {
                        "step": "NAVIGATION_FETCH",
                        "message": f"Browser session failed for {navigation_read_request.title}; trying fetch.",
                    },
                )
                navigation_tool_result = await _safe_browser_fetch()
    else:
        with trace_span("navigation_fetch", label="Navigation Fetch"):
            emit_event(
                "progress",
                {
                    "step": "NAVIGATION_FETCH",
                    "message": f"Fetching navigation target: {navigation_read_request.title}",
                },
            )
            navigation_tool_result = await _safe_browser_fetch()
        if str(navigation_tool_result.get("status") or "").strip() != "completed":
            if _should_try_browser_session_fallback():
                with trace_span("navigation_browser_session", label="Navigation Browser Session"):
                    emit_event(
                        "progress",
                        {
                            "step": "NAVIGATION_BROWSER_SESSION",
                            "message": f"Fetch failed for {navigation_read_request.title}; trying browser session.",
                        },
                    )
                    browser_session_result = await _safe_browser_session()
            else:
                emit_event(
                    "progress",
                    {
                        "step": "NAVIGATION_FETCH",
                        "message": (
                            f"Fetch failed for {navigation_read_request.title}; "
                            "skipping visual browser fallback for explicit target URL route."
                        ),
                    },
                )

    model = "browser_fetch"
    active_read_result: dict[str, Any] | None = None
    active_read_lane = "web_browser"
    if browser_session_result is not None and str(browser_session_result.get("status") or "").strip() == "completed":
        active_read_result = browser_session_result
        active_read_lane = "browser_session"
        model = "browser_session"
    elif navigation_tool_result is not None and str(navigation_tool_result.get("status") or "").strip() == "completed":
        active_read_result = navigation_tool_result
        active_read_lane = "web_browser"
        model = "browser_fetch"

    if active_read_result is None:
        if browser_session_result is not None:
            content = format_navigation_browser_session_response(navigation_read_request, browser_session_result)
            model = "browser_session"
        else:
            content = format_navigation_fetch_response(navigation_read_request, navigation_tool_result or {})
            model = "browser_fetch"
    elif navigation_read_request.operation == "read":
        if active_read_lane == "browser_session":
            content = format_navigation_browser_session_response(navigation_read_request, active_read_result)
            model = str((((active_read_result.get("output") or {}).get("evidence") or {}).get("model")) or "browser_session")
        else:
            content = format_navigation_fetch_response(navigation_read_request, active_read_result)
    elif (
        active_read_lane == "web_browser"
        and str(getattr(navigation_read_request, "open_strategy", "") or "").strip().lower() == "browser_fetch"
        and str(getattr(navigation_read_request, "target_mode", "") or "").strip().lower() == "target"
    ):
        content = format_navigation_fetch_response(navigation_read_request, active_read_result)
        model = "browser_fetch"
    else:
        if active_read_lane == "browser_session":
            analysis_prompt = build_navigation_browser_session_analysis_prompt(
                navigation_read_request,
                active_read_result,
            )
        else:
            analysis_prompt = build_navigation_analysis_prompt(navigation_read_request, active_read_result)
        model = models["reasoning"] if navigation_read_request.operation == "analyze" else models["fast"]
        try:
            with trace_span("reasoning", label="Reasoning / Response"):
                emit_event(
                    "progress",
                    {
                        "step": "REASONING",
                        "message": f"Analyzing navigation content using {model}...",
                    },
                )
                nav_system = ""
                if not str(model).strip().lower().startswith("gemma4"):
                    nav_system = "Tra loi bang tieng Viet, dua tren noi dung web da quan sat hoac trich xuat."
                content = await client.generate(
                    analysis_prompt,
                    model=model,
                    system_prompt=nav_system,
                    temperature=0.2,
                    timeout=client.settings.ollama_generation_timeout,
                )
        except Exception as exc:
            content = (
                format_navigation_browser_session_response(navigation_read_request, active_read_result)
                if active_read_lane == "browser_session"
                else format_navigation_fetch_response(navigation_read_request, active_read_result)
            )
            emit_event("error", {"message": format_model_error(exc)})
            model = "browser_session" if active_read_lane == "browser_session" else "browser_fetch"

    intent = IntentDecision(
        intent=f"{navigation_read_request.operation}_navigation_destination",
        mode="chat",
        complexity="low",
        needs_knowledge=False,
        needs_execution=False,
        answer_model="fast",
        refined_query=message,
        confidence=1.0,
    )
    navigation_detail = {
        "operation": navigation_read_request.operation,
        "title": navigation_read_request.title,
        "target": navigation_read_request.target,
        "open_strategy": getattr(navigation_read_request, "open_strategy", "web_browser"),
        **navigation_temporal_detail(navigation_read_request),
        "tool_status": (navigation_tool_result or {}).get("status"),
        "browser_session_status": (browser_session_result or {}).get("status"),
        "browser_session_used": active_read_lane == "browser_session",
        "visual_fallback_used": browser_session_result is not None and not prefer_browser_session,
    }
    return finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=intent,
        content=content,
        model=model,
        action="read_navigation_destination",
        primary_lane="tool",
        detail_key="navigation_read",
        detail_value=navigation_detail,
        result_sections={
            "navigation_memory": None,
            "navigation_read": navigation_detail,
        },
        surface_metadata=web_surface_metadata(message),
        event_emitter=event_emitter,
    )


async def handle_search_stage(
    *,
    message: str,
    session_id: str | None,
    turn_note: dict[str, Any],
    history,
    kb,
    memory_module,
    execution_module,
    client,
    models: dict[str, str],
    format_model_error,
    search_request,
    event_emitter,
    build_search_tool_request,
    execute_web_research_request_with_fallback,
    search_candidate_urls,
    build_crawler_tool_request,
    pick_article_candidates,
    build_extract_content_tool_request,
    build_fast_news_digest,
    finalize_short_circuit_turn,
    web_surface_metadata,
    trace_span,
):
    emit_event = event_emitter
    active_request = search_request or build_search_tool_request(message)
    search_result: dict[str, Any] = {"status": "failed", "detail": "search_not_run", "output": {"evidence": {}}}
    crawler_result: dict[str, Any] | None = None
    article_result: dict[str, Any] | None = None
    article_results: list[dict[str, Any]] = []
    crawled_url = ""

    with trace_span("web_search", label="Web Search"):
        emit_event(
            "progress",
            {
                "step": "WEB_SEARCH",
                "message": f"Searching trusted sources for: {active_request.target}",
            },
        )
        search_result = await execute_web_research_request_with_fallback(
            request=active_request,
            session_id=session_id,
            execution_module=execution_module,
        )

    search_evidence = dict((search_result.get("output") or {}).get("evidence") or {})
    candidate_urls = search_candidate_urls(search_evidence)

    for candidate_url in candidate_urls[:4]:
        with trace_span("web_crawler", label="Web Crawler"):
            emit_event(
                "progress",
                {
                    "step": "WEB_CRAWLER",
                    "message": f"Crawling source: {candidate_url}",
                },
            )
            crawler_result = await execute_web_research_request_with_fallback(
                request=build_crawler_tool_request(candidate_url),
                session_id=session_id,
                execution_module=execution_module,
            )
        crawler_evidence = dict((crawler_result.get("output") or {}).get("evidence") or {}) if crawler_result else {}
        has_signal = bool(crawler_evidence.get("news_articles") or crawler_evidence.get("headlines") or crawler_evidence.get("content"))
        if str((crawler_result or {}).get("status") or "").strip() == "completed" and has_signal:
            crawled_url = candidate_url
            for article_url, _article_title in pick_article_candidates(list(crawler_evidence.get("news_articles") or []), limit=3):
                with trace_span("web_extract_content", label="Article Extract"):
                    emit_event(
                        "progress",
                        {
                            "step": "WEB_CRAWLER",
                            "message": f"Extracting article content: {article_url}",
                        },
                    )
                    current_article_result = await execute_web_research_request_with_fallback(
                        request=build_extract_content_tool_request(article_url),
                        session_id=session_id,
                        execution_module=execution_module,
                    )
                article_results.append(current_article_result)
                current_article_evidence = dict((current_article_result.get("output") or {}).get("evidence") or {})
                if article_result is None:
                    article_result = current_article_result
                if str((current_article_result or {}).get("status") or "").strip() == "completed" and str(
                    current_article_evidence.get("main_content") or current_article_evidence.get("content") or ""
                ).strip():
                    if not article_result or not str(
                        dict((article_result.get("output") or {}).get("evidence") or {}).get("main_content") or ""
                    ).strip():
                        article_result = current_article_result
                    if crawled_url == candidate_url:
                        crawled_url = article_url
            break

    crawler_evidence = dict((crawler_result.get("output") or {}).get("evidence") or {}) if crawler_result else {}
    article_evidence = dict((article_result.get("output") or {}).get("evidence") or {}) if article_result else {}

    advisory = str(search_evidence.get("advisory") or "").strip()
    sources_available = list(search_evidence.get("sources_available") or [])
    news_items = list(crawler_evidence.get("news_articles") or [])
    if not news_items:
        news_items = list(search_evidence.get("news_articles") or [])
    article_summaries = list(search_evidence.get("articles") or [])
    extracted_articles: list[dict[str, str]] = []
    news_titles_by_url = {
        str(item[0] or "").strip(): str(item[1] or "").strip()
        for item in news_items
        if isinstance(item, (list, tuple)) and len(item) > 1
    }
    for current_article_result in article_results:
        current_article_evidence = dict((current_article_result.get("output") or {}).get("evidence") or {})
        article_url = str(current_article_evidence.get("url") or "").strip()
        article_body = str(current_article_evidence.get("main_content") or current_article_evidence.get("content") or "").strip()
        if not article_url or not article_body:
            continue
        extracted_articles.append(
            {
                "url": article_url,
                "title": news_titles_by_url.get(article_url, ""),
                "content": article_body,
            }
        )
    if not extracted_articles:
        for item in article_summaries:
            if not isinstance(item, dict):
                continue
            article_url = str(item.get("url") or "").strip()
            article_title = str(item.get("title") or "").strip()
            article_body = str(item.get("summary") or item.get("content") or "").strip()
            if not article_url or not article_body:
                continue
            extracted_articles.append(
                {
                    "url": article_url,
                    "title": article_title,
                    "content": article_body,
                }
            )
    crawled_text = "\n\n".join(article.get("content") or "" for article in extracted_articles[:3]).strip()
    if not crawled_text:
        crawled_text = str(
            article_evidence.get("main_content")
            or article_evidence.get("content")
            or crawler_evidence.get("main_content")
            or crawler_evidence.get("text")
            or crawler_evidence.get("content")
            or ""
        ).strip()

    evidence_parts: list[str] = []
    if advisory:
        evidence_parts.append(advisory)
    if crawled_url:
        evidence_parts.append(f"URL đã crawl: {crawled_url}")
    else:
        fallback_primary_url = str(search_evidence.get("primary_url") or "").strip()
        if fallback_primary_url:
            evidence_parts.append(f"URL nguồn chính: {fallback_primary_url}")
    if sources_available:
        evidence_parts.append(f"Nguồn tham khảo: {', '.join(str(s) for s in sources_available[:6])}")
    if news_items:
        for item in news_items[:5]:
            if isinstance(item, (list, tuple)) and len(item) > 1:
                evidence_parts.append(f"- {item[1]}")
            elif isinstance(item, str):
                evidence_parts.append(f"- {item}")
    if extracted_articles:
        for index, article in enumerate(extracted_articles[:3], start=1):
            article_title = str(article.get("title") or f"Bài {index}").strip()
            article_url = str(article.get("url") or "").strip()
            article_body = str(article.get("content") or "").strip()
            article_block = [f"Bài {index}: {article_title}"]
            if article_url:
                article_block.append(f"URL: {article_url}")
            if article_body:
                article_block.append(f"Nội dung:\n{article_body[:900]}")
            evidence_parts.append("\n".join(article_block))
    elif crawled_text:
        evidence_parts.append(f"Nội dung crawl:\n{crawled_text[:1200]}")

    evidence_block = "\n".join(evidence_parts).strip()
    synthesis_model = models["fast"]
    if extracted_articles:
        with trace_span("search_digest", label="Search Digest"):
            emit_event(
                "progress",
                {"step": "REASONING", "message": "Tóm tắt nhanh từ các bài viết đã crawl."},
            )
            content = build_fast_news_digest(
                query=str(active_request.target or "").strip(),
                extracted_articles=extracted_articles,
                news_items=news_items,
            )
        synthesis_model = "search_digest"
    elif news_items:
        with trace_span("search_digest", label="Search Digest"):
            emit_event(
                "progress",
                {"step": "REASONING", "message": "Tóm tắt nhanh từ headline đã crawl."},
            )
            content = build_fast_news_digest(
                query=str(active_request.target or "").strip(),
                extracted_articles=[],
                news_items=news_items,
            )
        synthesis_model = "search_digest"
    elif evidence_block:
        synthesis_model = models["fast"]
        synthesis_prompt = (
            "Tom tat ngan bang tieng Viet cac tin moi/noi dung moi dua tren evidence web sau. "
            "Khong bịa them; chi su dung thong tin co trong evidence. Neu evidence qua yeu, noi ro gioi han nay.\n\n"
            f"[WEB_SEARCH_EVIDENCE]\n{evidence_block[:1800]}"
        )
        try:
            with trace_span("search_digest", label="Search Digest"):
                emit_event(
                    "progress",
                    {"step": "REASONING", "message": f"Tong hop evidence tim kiem bang {synthesis_model}."},
                )
                content = await client.generate(
                    synthesis_prompt,
                    model=synthesis_model,
                    system_prompt="Tra loi bang tieng Viet, ngan gon, chi dua tren evidence web da cho.",
                    temperature=0.2,
                    timeout=client.settings.ollama_generation_timeout,
                )
                synthesis_model = str(getattr(client, "last_model_used", "") or synthesis_model)
        except Exception as exc:
            content = (
                "JARVIS da tim/crawl duoc evidence web nhung chua trich xuat du bai viet co noi dung dai. "
                "Day la digest an toan tu nguon da thu thap, khong bia them:\n\n"
                f"{evidence_block[:1800]}"
            )
            synthesis_model = "search_digest"
            emit_event("error", {"message": format_model_error(exc)})
    else:
        content = "Khong tim thay thong tin tu cac nguon tin tuc."
        synthesis_model = "search_fallback"

    return finalize_short_circuit_turn(
        history=history,
        kb=kb,
        memory_module=memory_module,
        message=message,
        session_id=session_id,
        turn_note=turn_note,
        intent=IntentDecision(
            mode="research",
            intent="web_search_news",
            complexity="medium",
            needs_knowledge=True,
            needs_execution=True,
            refined_query=str(active_request.target or "").strip(),
            answer_model="fast",
            confidence=0.88,
        ),
        content=content,
        model=synthesis_model,
        action="search_web_fresh_news",
        primary_lane="tool",
        detail_key="web_search",
        detail_value={
            "query": str(active_request.target or "").strip(),
            "search_status": search_result.get("status"),
            "crawler_status": (crawler_result or {}).get("status"),
            "article_status": (article_result or {}).get("status"),
            "article_count": (
                len(extracted_articles)
                if extracted_articles
                else (len(news_items) if news_items else None)
            ),
            "headline_count": len(news_items) if news_items else 0,
            "source_count": len(sources_available) if sources_available else 0,
            "extracted_article_count": len(extracted_articles),
            "article_content_chars": len(crawled_text or str(search_evidence.get("content") or "")),
            "has_crawl_signal": bool(news_items or crawled_text or str(search_evidence.get("content") or "").strip()),
            "primary_url": str(search_evidence.get("primary_url") or "").strip(),
            "crawled_url": crawled_url,
        },
        result_sections={
            "web_search": {
                "search": search_result,
                "crawler": crawler_result,
                "article": article_result,
                "articles": article_results,
            }
        },
        surface_metadata=web_surface_metadata(message),
        event_emitter=event_emitter,
    )
