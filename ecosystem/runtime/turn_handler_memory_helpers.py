from __future__ import annotations

import asyncio
from types import SimpleNamespace

from ecosystem.kernel.execution_handoff import execute_memory_recall_async, execute_navigation_memory_skill_async


async def recover_knowledge_with_skill_fallback(
    *,
    kb,
    memory_module,
    query: str,
    session_id: str | None = None,
    top_k: int | None = None,
    profile_id: str | None = None,
) -> dict:
    recovery = await execute_memory_recall_async(
        query,
        kb=kb,
        top_k=top_k,
        profile_id=profile_id,
        session_id=session_id,
    )
    if recovery is not None:
        return recovery
    return await memory_module.recover_knowledge(kb, query, top_k=top_k, profile_id=profile_id)


async def save_navigation_destination_with_skill_fallback(
    *,
    memory_module,
    navigation_memory,
    navigation_save_request,
    session_id: str | None = None,
):
    payload = await execute_navigation_memory_skill_async(
        operation="save_navigation_destination",
        parameters={
            "title": navigation_save_request.title,
            "target": navigation_save_request.target,
            "aliases": list(navigation_save_request.aliases),
            "type": navigation_save_request.type,
            "open_strategy": navigation_save_request.open_strategy,
        },
        session_id=session_id,
    )
    if payload is not None:
        detail = dict(payload.get("navigation_memory") or {})
        destination = SimpleNamespace(**dict(detail.get("destination") or {}))
        return SimpleNamespace(
            operation=str(detail.get("operation") or "").strip(),
            destination=destination,
            path=str(detail.get("path") or "").strip(),
        )
    return await asyncio.to_thread(
        memory_module.upsert_navigation_destination,
        navigation_memory,
        navigation_save_request,
    )


async def save_preferred_site_with_skill_fallback(
    *,
    memory_module,
    navigation_memory,
    preferred_site_save_request,
    session_id: str | None = None,
):
    payload = await execute_navigation_memory_skill_async(
        operation="save_preferred_site",
        parameters={
            "site_key": preferred_site_save_request.site_key,
            "target": preferred_site_save_request.target,
            "label": getattr(preferred_site_save_request, "label", ""),
        },
        session_id=session_id,
    )
    if payload is not None:
        detail = dict(payload.get("preferred_site") or {})
        return SimpleNamespace(
            operation=str(detail.get("operation") or "").strip(),
            site_key=str(detail.get("site_key") or "").strip(),
            target=str(detail.get("target") or "").strip(),
            path=str(detail.get("path") or "").strip(),
        )
    return await asyncio.to_thread(
        memory_module.upsert_preferred_site,
        navigation_memory,
        preferred_site_save_request,
    )