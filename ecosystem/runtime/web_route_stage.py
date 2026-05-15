from __future__ import annotations

from typing import Any


async def resolve_web_route(
    *,
    route_envelope: dict[str, Any] | None,
    models: dict[str, str],
    web_route_from_envelope,
):
    return web_route_from_envelope(route_envelope, message="", models=models)


async def resolve_web_route_with_compat_fallback(
    *,
    message: str,
    route_envelope: dict[str, Any] | None,
    models: dict[str, str],
    browser_context: dict[str, str],
    memory_module,
    navigation_memory,
    client,
    web_route_from_envelope,
    plan_web_route,
):
    route = resolve_web_route(
        route_envelope=route_envelope,
        models=models,
        web_route_from_envelope=web_route_from_envelope,
    )
    if route is not None:
        return route
    return await plan_web_route(
        message=message,
        client=client,
        models=models,
        browser_context=browser_context,
        memory_module=memory_module,
        navigation_memory=navigation_memory,
    )