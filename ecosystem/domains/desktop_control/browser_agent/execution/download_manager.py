from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class DownloadIntent:
    label: str
    mime_hint: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def remember_download_intent(store: list[DownloadIntent], intent: DownloadIntent) -> None:
    store.append(intent)
