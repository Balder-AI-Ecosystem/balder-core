from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RouteCache:
    """Signals for ranker only; must not override safety policy."""

    url_to_action_key: dict[str, str] = field(default_factory=dict)

    def remember(self, url: str, action_key: str) -> None:
        self.url_to_action_key[url] = action_key

    def boost_for_url(self, url: str) -> float:
        return 0.25 if url in self.url_to_action_key else 0.0
