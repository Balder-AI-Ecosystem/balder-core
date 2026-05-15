from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PageType = Literal[
    "unknown",
    "landing",
    "login",
    "dashboard",
    "billing",
    "settings",
    "form",
    "search",
    "modal",
]

PageStateSource = Literal["extension", "accessibility", "cdp", "vision", "ocr"]


class BrowserNavigationState(BaseModel):
    model_config = ConfigDict(extra="allow")

    loading: bool = False
    redirect_chain: list[str] = Field(default_factory=list)
    download_pending: bool = False
    popup_open: bool = False


class BrowserPageState(BaseModel):
    """Structured page snapshot contract (additive; not yet the sole observe_page output)."""

    model_config = ConfigDict(extra="allow")

    url: str = ""
    title: str = ""
    page_type: PageType = "unknown"
    dialogs: list[dict[str, Any]] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    toolbars: list[dict[str, Any]] = Field(default_factory=list)
    links: list[dict[str, Any]] = Field(default_factory=list)
    content_items: list[dict[str, Any]] = Field(default_factory=list)
    elements: list[dict[str, Any]] = Field(default_factory=list)
    primary_actions: list[dict[str, Any]] = Field(default_factory=list)
    navigation_state: BrowserNavigationState = Field(default_factory=BrowserNavigationState)
    source: PageStateSource = "extension"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
