from __future__ import annotations

import re
from typing import Any

from .schemas.page_state_schema import BrowserPageState, PageStateSource
from .sensors.dom_reader import read_dom_outline
from .sensors.page_classifier import classify_page

_URL_RE = re.compile(r"https?://[^\s)>\]]+")
_GENERIC_ITEM_LABELS = {
    "log in",
    "login",
    "sign in",
    "sign up",
    "submit",
    "cancel",
    "search",
    "menu",
    "home",
}


def _infer_source(evidence: dict[str, Any]) -> PageStateSource:
    via = str(evidence.get("via") or "").lower()
    model = str(evidence.get("model") or "").lower()
    if "extension" in via or model == "browser_extension":
        return "extension"
    if "cdp" in model or via == "browser_cdp":
        return "cdp"
    if "ocr" in model or "windows_ocr" in model:
        return "ocr"
    if model:
        return "vision"
    return "extension"


def _clean_text(value: Any, *, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def _normalize_key(value: str) -> str:
    return _clean_text(value, limit=300).lower()


def _dedupe_entries(items: list[dict[str, Any]], *, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    seen: set[tuple[str, ...]] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        signature = tuple(_normalize_key(str(item.get(key) or "")) for key in keys)
        if not any(signature):
            continue
        if signature in seen:
            continue
        seen.add(signature)
        deduped.append(item)
    return deduped


def _control_items(evidence: dict[str, Any]) -> list[dict[str, Any]]:
    raw_items = evidence.get("elements")
    if not isinstance(raw_items, list):
        forms = evidence.get("forms")
        raw_items = list(forms.get("controls") or []) if isinstance(forms, dict) else []
    controls: list[dict[str, Any]] = []
    for item in raw_items[:120]:
        if not isinstance(item, dict):
            continue
        label = _clean_text(
            item.get("label") or item.get("text") or item.get("placeholder") or item.get("name") or "",
            limit=300,
        )
        if not label:
            continue
        controls.append(
            {
                "tag": _clean_text(item.get("tag") or "", limit=40),
                "label": label,
                "type": _clean_text(item.get("type") or "", limit=60),
                "name": _clean_text(item.get("name") or "", limit=120),
                "placeholder": _clean_text(item.get("placeholder") or "", limit=200),
                "required": bool(item.get("required")),
                "checked": bool(item.get("checked")),
                "options": [
                    _clean_text(option, limit=120)
                    for option in list(item.get("options") or [])[:40]
                    if _clean_text(option, limit=120)
                ],
            }
        )
    return _dedupe_entries(controls, keys=("tag", "type", "label", "name", "placeholder"))


def _build_primary_actions(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    primary_actions: list[dict[str, Any]] = []
    for element in elements:
        tag = _normalize_key(str(element.get("tag") or ""))
        element_type = _normalize_key(str(element.get("type") or ""))
        if tag in {"button", "a"} or element_type in {"button", "submit"} or "submit" in element_type:
            primary_actions.append(dict(element))
    return _dedupe_entries(primary_actions, keys=("label", "tag", "type"))[:20]


def _build_links(elements: list[dict[str, Any]], visible_text: str) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    for element in elements:
        tag = _normalize_key(str(element.get("tag") or ""))
        element_type = _normalize_key(str(element.get("type") or ""))
        if tag != "a" and element_type != "link":
            continue
        label = _clean_text(element.get("label") or "", limit=300)
        if not label:
            continue
        links.append({"label": label, "kind": "anchor"})
    for match in _URL_RE.findall(visible_text or "")[:12]:
        links.append({"label": match, "url": match, "kind": "url"})
    return _dedupe_entries(links, keys=("label", "url", "kind"))[:20]


def _build_content_items(
    *,
    key_points: list[str],
    elements: list[dict[str, Any]],
    primary_actions: list[dict[str, Any]],
    links: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    excluded = {
        _normalize_key(str(item.get("label") or ""))
        for item in [*primary_actions, *links, *elements]
        if _normalize_key(str(item.get("label") or ""))
    }
    items: list[dict[str, Any]] = []
    for value in key_points[:40]:
        label = _clean_text(value, limit=240)
        key = _normalize_key(label)
        if not label or key in excluded or key in _GENERIC_ITEM_LABELS:
            continue
        if len(label) < 3:
            continue
        items.append({"label": label, "kind": "content"})
    return _dedupe_entries(items, keys=("label", "kind"))[:20]


def _build_toolbars(primary_actions: list[dict[str, Any]], links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    toolbar_items = []
    for item in [*primary_actions[:6], *links[:6]]:
        label = _clean_text(item.get("label") or "", limit=200)
        if label:
            toolbar_items.append({"label": label, "kind": str(item.get("kind") or item.get("tag") or "action")})
    toolbar_items = _dedupe_entries(toolbar_items, keys=("label", "kind"))[:8]
    if not toolbar_items:
        return []
    return [{"label": "Primary toolbar", "items": toolbar_items, "count": len(toolbar_items)}]


def _build_sections(
    *,
    summary: str,
    primary_actions: list[dict[str, Any]],
    links: list[dict[str, Any]],
    content_items: list[dict[str, Any]],
    form_fields: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    sections: list[dict[str, Any]] = []
    if summary:
        sections.append({"kind": "overview", "label": "Overview", "summary": summary})
    if primary_actions:
        sections.append(
            {
                "kind": "toolbar",
                "label": "Primary actions",
                "count": len(primary_actions),
                "items": [{"label": str(item.get("label") or "")} for item in primary_actions[:8]],
            }
        )
    if links:
        sections.append(
            {
                "kind": "links",
                "label": "Followable links",
                "count": len(links),
                "items": [{"label": str(item.get("label") or "")} for item in links[:8]],
            }
        )
    if content_items:
        sections.append(
            {
                "kind": "content",
                "label": "Content items",
                "count": len(content_items),
                "items": [{"label": str(item.get("label") or "")} for item in content_items[:8]],
            }
        )
    if form_fields:
        sections.append(
            {
                "kind": "form",
                "label": "Form controls",
                "count": len(form_fields),
                "items": [{"label": str(item.get("label") or "")} for item in form_fields[:8]],
            }
        )
    return sections[:8]


def page_state_from_observe_evidence(evidence: dict[str, Any]) -> dict[str, Any] | None:
    """Build structured BrowserPageState dict from observe_page evidence (additive)."""

    if not evidence:
        return None
    url = str(evidence.get("observed_url") or evidence.get("url") or evidence.get("target") or "").strip()
    title = str(evidence.get("window_title") or evidence.get("page_hint") or "").strip()
    summary = str(evidence.get("summary") or "")
    visible_text = str(evidence.get("visible_text") or "")
    if not url and not title and not visible_text and not summary:
        return None
    page_type = classify_page(url=url, title=title)
    elements = _control_items(evidence)
    if not elements and isinstance(evidence.get("key_points"), list):
        for kp in list(evidence.get("key_points") or [])[:40]:
            label = _clean_text(kp, limit=240)
            if label:
                elements.append({"label": label, "type": "hint", "tag": "", "name": ""})
    key_points = [_clean_text(item, limit=240) for item in list(evidence.get("key_points") or [])[:40] if _clean_text(item, limit=240)]
    primary_actions = _build_primary_actions(elements)
    links = _build_links(elements, visible_text)
    content_items = _build_content_items(
        key_points=key_points,
        elements=elements,
        primary_actions=primary_actions,
        links=links,
    )
    form_fields = [
        dict(item)
        for item in elements
        if _normalize_key(str(item.get("tag") or "")) in {"input", "textarea", "select"}
        or _normalize_key(str(item.get("type") or "")) in {"email", "password", "search", "text"}
    ][:20]
    toolbars = _build_toolbars(primary_actions, links)
    sections = _build_sections(
        summary=_clean_text(summary or visible_text[:400], limit=400),
        primary_actions=primary_actions,
        links=links,
        content_items=content_items,
        form_fields=form_fields,
    )
    dom_payload: dict[str, Any] | None = None
    if elements:
        dom_payload = {"nodes": elements}
    outline = read_dom_outline(dom_payload) if dom_payload else read_dom_outline(None)
    confidence = float(evidence.get("confidence") or 0.85)
    state = BrowserPageState(
        url=url,
        title=title,
        page_type=page_type,
        sections=sections,
        toolbars=toolbars,
        links=links,
        content_items=content_items,
        elements=elements,
        primary_actions=primary_actions[:20],
        source=_infer_source(evidence),
        confidence=min(1.0, max(0.0, confidence)),
    )
    out = state.model_dump()
    if outline.raw_node_count or outline.tag_counts:
        out["dom_outline"] = {
            "tag_counts": outline.tag_counts,
            "interactive_hints": outline.interactive_hints[:15],
            "raw_node_count": outline.raw_node_count,
        }
    out["human_summary"] = summary or visible_text[:400]
    return out
