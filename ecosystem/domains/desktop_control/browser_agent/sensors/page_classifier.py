from __future__ import annotations

import re

from ..schemas.page_state_schema import PageType


def classify_page(*, url: str, title: str) -> PageType:
    u = (url or "").lower()
    t = (title or "").lower()
    if "login" in u or "signin" in u or "sign-in" in u or "login" in t:
        return "login"
    if "billing" in u or "invoice" in u or "billing" in t:
        return "billing"
    if "settings" in u or "preferences" in u or "settings" in t:
        return "settings"
    if "search" in u or "/search" in u or "search" in t:
        return "search"
    if re.search(r"\b(form|register|signup|sign-up)\b", u) or re.search(
        r"\b(form|register|sign up|signup)\b", t
    ):
        return "form"
    if "dashboard" in u or "home" in u or "dashboard" in t:
        return "dashboard"
    return "unknown"
