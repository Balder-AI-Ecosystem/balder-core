from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..schemas.page_state_schema import BrowserPageState


@dataclass
class NetworkObserverState:
    last_url: str = ""
    loading: bool = False
    redirect_chain: list[str] = field(default_factory=list)
    download_pending: bool = False
    popup_open: bool = False

    def apply_event(self, event: dict[str, Any]) -> None:
        et = str(event.get("type") or "").lower()
        if et == "url_change":
            url = str(event.get("url") or "")
            if url and url != self.last_url:
                if self.last_url:
                    self.redirect_chain.append(self.last_url)
                self.last_url = url
        elif et == "loading":
            self.loading = bool(event.get("value", False))
        elif et == "download_start":
            self.download_pending = True
        elif et == "popup_open":
            self.popup_open = True
        elif et == "popup_close":
            self.popup_open = False


def merge_navigation_into_page_state(page: BrowserPageState, net: NetworkObserverState) -> BrowserPageState:
    nav = page.navigation_state.model_copy(deep=True)
    if net.last_url:
        page = page.model_copy(update={"url": net.last_url})
    nav.loading = net.loading
    nav.redirect_chain = list(net.redirect_chain)
    nav.download_pending = net.download_pending
    nav.popup_open = net.popup_open
    return page.model_copy(update={"navigation_state": nav})
