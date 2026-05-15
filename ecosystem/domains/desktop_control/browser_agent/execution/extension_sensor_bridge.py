from __future__ import annotations

from typing import Any

from ..schemas.page_state_schema import BrowserPageState


def extension_sensor_merge(page: BrowserPageState, extension_blob: dict[str, Any] | None) -> BrowserPageState:
    if not extension_blob:
        return page
    url = str(extension_blob.get("url") or "").strip()
    title = str(extension_blob.get("title") or "").strip()
    update: dict[str, Any] = {}
    if url:
        update["url"] = url
    if title:
        update["title"] = title
    if extension_blob.get("elements") and isinstance(extension_blob["elements"], list):
        update["elements"] = list(extension_blob["elements"])
    return page.model_copy(update=update) if update else page
