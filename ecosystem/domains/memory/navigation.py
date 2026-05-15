from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from ecosystem.config import get_settings


URL_PATTERN = re.compile(r"https?://[^\s`'\"<>]+", re.IGNORECASE)
SAVE_VERB_PREFIXES = ("luu ", "lưu ", "save ", "them ", "thêm ", "tao ", "tạo ")
SAVE_ALIAS_PREFIX = re.compile(
    r"^(?:la|là|as|ten la|tên là|voi ten|với tên|alias|ten|tên)\s+",
    flags=re.IGNORECASE,
)
SAVE_EQUALS_PREFIX = re.compile(
    r"^(?:lưu|luu|save|thêm|them|tạo|tao)(?:\s+(?:link|url|destination))?\s+(.+?)\s*=\s*$",
    flags=re.IGNORECASE,
)
SAVE_INTENT_PREFIXES = (
    "luu ",
    "save ",
    "them ",
    "tao ",
    "luu lai ",
    "luu lai trang nay ",
    "luu lai link nay ",
    "nho ",
    "nho giup toi ",
    "nho dum toi ",
    "ghi nho ",
    "ghi nho giup toi ",
    "ghi lai ",
)
SAVE_TARGET_HINTS = (
    "link nay",
    "url nay",
    "trang nay",
    "link do",
    "url do",
    "trang do",
    "link",
    "url",
    "trang",
    "page nay",
    "page do",
    "page",
)
SAVE_INLINE_TITLE_PATTERN = re.compile(
    r"(?:ten la|tên là|dat ten la|đặt tên là|goi la|gọi là|voi ten|với tên|alias|as)\s+(.+?)\s*$",
    flags=re.IGNORECASE,
)
READ_PREFIXES = (
    ("read ", "read"),
    ("doc ", "read"),
    ("đọc ", "read"),
    ("tim trang ", "read"),
    ("tim page ", "read"),
    ("xem ", "read"),
    ("xem noi dung ", "read"),
    ("xem nội dung ", "read"),
    ("noi dung ", "read"),
    ("nội dung ", "read"),
    ("tom tat ", "summarize"),
    ("tóm tắt ", "summarize"),
    ("summarize ", "summarize"),
    ("summary ", "summarize"),
    ("phan tich ", "analyze"),
    ("phân tích ", "analyze"),
    ("analyze ", "analyze"),
    ("analysis ", "analyze"),
)
CLICK_PREFIX = re.compile(
    r"^(?:click|bam|b\u1ea5m|an vao|\u1ea5n vao)\s+(.+)$",
    flags=re.IGNORECASE,
)
FILL_PREFIX = re.compile(
    r"^(?:fill|dien|\u0111i\u1ec1n|nhap|nh\u1eadp)\s+(.+)$",
    flags=re.IGNORECASE,
)
SUBJECT_SPLITTER = re.compile(
    r"\s+(?:tren|tr\u00ean|on|t\u1ea1i)\s+",
    flags=re.IGNORECASE,
)
WORKFLOW_SPLITTER = re.compile(
    r"\s+(?:roi|r\u1ed3i|sau do|sau \u0111\u00f3|then|and then|tiep theo|ti\u1ebfp theo)\s+",
    flags=re.IGNORECASE,
)
FILL_VALUE_SPLITTERS = (
    re.compile(r"\s*=\s*"),
    re.compile(
        r"\s+(?:la|l\u00e0|as|gia tri|gi\u00e1 tr\u1ecb|voi gia tri|v\u1edbi gi\u00e1 tr\u1ecb)\s+",
        flags=re.IGNORECASE,
    ),
)


@dataclass(frozen=True)
class NavigationDestination:
    id: str
    type: str
    title: str
    aliases: tuple[str, ...]
    target: str
    open_strategy: str
    notes: str = ""
    status: str = "active"


@dataclass(frozen=True)
class NavigationSaveRequest:
    title: str
    target: str
    aliases: tuple[str, ...] = ()
    type: str = "web"
    open_strategy: str = "browser_session"


@dataclass(frozen=True)
class NavigationSaveResult:
    operation: str
    destination: NavigationDestination
    path: str


@dataclass(frozen=True)
class PreferredSiteSaveRequest:
    site_key: str
    target: str
    label: str = ""


@dataclass(frozen=True)
class PreferredSiteSaveResult:
    operation: str
    site_key: str
    target: str
    path: str


@dataclass(frozen=True)
class NavigationReadRequest:
    operation: str
    title: str
    target: str
    open_strategy: str = "web_browser"
    question: str = ""
    topic: str = ""
    time_scope: str = ""
    scope: str = ""
    target_mode: str = ""
    response_mode: str = ""


@dataclass(frozen=True)
class WebQuestionParseResult:
    matched: bool = False
    topic: str = ""
    time_scope: str = ""
    scope: str = ""
    search_query: str = ""
    target_mode: str = ""
    response_mode: str = ""
    question: str = ""


@dataclass(frozen=True)
class NavigationInteractionRequest:
    operation: str
    label: str
    value: str = ""
    title: str = ""
    target: str | None = None
    open_strategy: str = "browser_session"
    submit: bool = False


class NavigationMemory:
    def __init__(self, *, settings=None, storage_path: Path | None = None) -> None:
        settings = settings or get_settings()
        self.settings = settings
        self.storage_path = storage_path or (
            settings.external_brain_dir / "user" / "navigation" / "destinations.json"
        )
        self.preferences_path = settings.external_brain_dir / "user" / "preferences" / "preferences.json"

    def list_destinations(self) -> list[NavigationDestination]:
        payload = self._read_payload()
        items = payload.get("items") or []
        destinations: list[NavigationDestination] = []
        for item in items:
            destination = self._destination_from_item(item)
            if destination is not None:
                destinations.append(destination)
        return destinations

    def resolve_open_target(self, query: str) -> NavigationDestination | None:
        normalized_query = _normalize(query)
        best_match: NavigationDestination | None = None
        best_score = 0
        for destination in self.list_destinations():
            if destination.status.lower() != "active":
                continue
            candidates = [destination.title, *destination.aliases]
            for candidate in candidates:
                score = self._match_score(normalized_query, _normalize(candidate))
                if score > best_score:
                    best_score = score
                    best_match = destination
        return best_match

    def parse_save_request(self, message: str) -> NavigationSaveRequest | None:
        raw_message = str(message or "").strip()
        if not raw_message:
            return None
        normalized_message = _normalize(raw_message)
        if not _looks_like_save_request(normalized_message):
            return None

        url_match = URL_PATTERN.search(raw_message)
        if not url_match:
            return None
        target = _clean_url(url_match.group(0))
        if not self._is_supported_url(target):
            return None

        prefix_raw = raw_message[: url_match.start()].strip()
        suffix_raw = raw_message[url_match.end() :].strip()

        title = ""
        if suffix_raw:
            stripped_suffix = SAVE_ALIAS_PREFIX.sub("", suffix_raw).strip()
            if stripped_suffix != suffix_raw or not prefix_raw.endswith("="):
                title = _clean_title(stripped_suffix)
            if not title:
                title = _extract_save_inline_title(suffix_raw)
        if not title and prefix_raw:
            equals_match = SAVE_EQUALS_PREFIX.match(prefix_raw)
            if equals_match:
                title = _clean_title(equals_match.group(1))
        if not title and prefix_raw:
            title = _extract_save_inline_title(prefix_raw)
        if not title:
            title = _default_title_for_target(target)

        aliases = tuple(dict.fromkeys(alias for alias in (title,) if alias))
        return NavigationSaveRequest(title=title, target=target, aliases=aliases)

    def parse_preferred_site_save_request(self, message: str) -> PreferredSiteSaveRequest | None:
        raw_message = str(message or "").strip()
        if not raw_message:
            return None
        normalized_message = _normalize(raw_message)
        if not any(marker in normalized_message for marker in _PREFERRED_SITE_MARKERS):
            return None
        url_match = URL_PATTERN.search(raw_message)
        if not url_match:
            return None
        target = _clean_url(url_match.group(0))
        if not self._is_supported_url(target):
            return None
        site_key = _preferred_site_key_from_message(normalized_message)
        if not site_key:
            return None
        return PreferredSiteSaveRequest(
            site_key=site_key,
            target=target,
            label=_default_title_for_target(target),
        )

    def upsert_destination(self, request: NavigationSaveRequest) -> NavigationSaveResult:
        payload = self._read_payload()
        items = [item for item in (payload.get("items") or []) if isinstance(item, dict)]
        payload["schema_version"] = int(payload.get("schema_version") or 1)

        normalized_title = _normalize(request.title)
        normalized_aliases = {_normalize(alias) for alias in request.aliases if alias}
        target = _clean_url(request.target)
        matched_index = self._find_existing_index(items, normalized_title, normalized_aliases, target)

        operation = "created"
        if matched_index is None:
            item = {
                "id": self._allocate_id(items, request.title, target),
                "type": request.type,
                "title": request.title,
                "aliases": list(request.aliases),
                "target": target,
                "open_strategy": request.open_strategy,
                "notes": "",
                "status": "active",
            }
            items.append(item)
        else:
            item = dict(items[matched_index])
            operation = "unchanged"

            existing_title = str(item.get("title") or "").strip()
            if not existing_title:
                item["title"] = request.title
                operation = "updated"

            if str(item.get("target") or "").strip() != target:
                item["target"] = target
                operation = "updated"

            if str(item.get("status") or "").strip().lower() != "active":
                item["status"] = "active"
                operation = "updated"

            if not str(item.get("open_strategy") or "").strip():
                item["open_strategy"] = request.open_strategy
                operation = "updated"

            merged_aliases = _merge_aliases(
                item.get("aliases") or [],
                request.aliases,
                [request.title],
            )
            if merged_aliases != list(item.get("aliases") or []):
                item["aliases"] = merged_aliases
                operation = "updated"

            if not str(item.get("id") or "").strip():
                item["id"] = self._allocate_id(items, request.title, target)
                operation = "updated"

            if not str(item.get("type") or "").strip():
                item["type"] = request.type
                operation = "updated"

            items[matched_index] = item

        payload["items"] = items
        self._write_payload(payload)
        destination = self._destination_from_item(item)
        if destination is None:
            raise RuntimeError("Navigation destination became invalid after upsert.")
        return NavigationSaveResult(
            operation=operation,
            destination=destination,
            path=str(self.storage_path),
        )

    def upsert_preferred_site(self, request: PreferredSiteSaveRequest) -> PreferredSiteSaveResult:
        payload = self._read_preferences_payload()
        preferred_sites = payload.get("preferred_sites")
        if not isinstance(preferred_sites, dict):
            preferred_sites = {}
        site_key = _normalize(request.site_key)
        target = _clean_url(request.target)
        previous = str(preferred_sites.get(site_key) or "").strip()
        operation = "created" if not previous else ("updated" if previous != target else "unchanged")
        preferred_sites[site_key] = target
        payload["preferred_sites"] = preferred_sites
        self._write_preferences_payload(payload)
        return PreferredSiteSaveResult(
            operation=operation,
            site_key=site_key,
            target=target,
            path=str(self.preferences_path),
        )

    def parse_read_request(
        self,
        message: str,
        *,
        default_title: str = "",
        default_target: str = "",
        default_open_strategy: str = "browser_session",
    ) -> NavigationReadRequest | None:
        raw_message = str(message or "").strip()
        if not raw_message:
            return None
        normalized_message = _normalize(raw_message)

        operation = ""
        subject = ""
        for prefix, candidate_operation in READ_PREFIXES:
            if normalized_message.startswith(prefix):
                operation = candidate_operation
                subject = raw_message[len(prefix) :].strip()
                break
        if not operation:
            return _parse_soft_web_question(
                raw_message,
                normalized_message=normalized_message,
                default_title=default_title,
                default_target=default_target,
                default_open_strategy=default_open_strategy,
            )

        url_match = URL_PATTERN.search(raw_message)
        if url_match:
            target = _clean_url(url_match.group(0))
            if self._is_supported_url(target):
                return NavigationReadRequest(
                    operation=operation,
                    title=_default_title_for_target(target),
                    target=target,
                    open_strategy="web_browser",
                )

        contextual_title = _clean_title(default_title) or (
            _default_title_for_target(default_target) if str(default_target or "").strip() else ""
        )
        contextual_request = (
            NavigationReadRequest(
                operation=operation,
                title=contextual_title or "browser hien tai",
                target=str(default_target or "").strip(),
                open_strategy=str(default_open_strategy or "browser_session").strip() or "browser_session",
            )
            if contextual_title or str(default_target or "").strip()
            else None
        )

        if not subject:
            return contextual_request

        destination = self.resolve_open_target(subject)
        if destination is None:
            if contextual_request is not None and _matches_contextual_subject(subject, contextual_title, str(default_target or "")):
                return contextual_request
            return None
        return NavigationReadRequest(
            operation=operation,
            title=destination.title or destination.id,
            target=destination.target,
            open_strategy=destination.open_strategy or "browser_session",
        )

    def parse_interaction_request(
        self,
        message: str,
        *,
        default_title: str = "",
        default_target: str | None = None,
        default_open_strategy: str = "browser_session",
    ) -> NavigationInteractionRequest | None:
        raw_message = str(message or "").strip()
        if not raw_message:
            return None

        contextual_target = _build_contextual_target(
            default_title=default_title,
            default_target=default_target,
            default_open_strategy=default_open_strategy,
        )

        click_match = CLICK_PREFIX.match(raw_message)
        if click_match:
            body = str(click_match.group(1) or "").strip()
            label_raw, subject_raw = _split_subject_from_tail(body)
            label = _clean_title(label_raw)
            if not label:
                return None
            resolved_target = self._resolve_interaction_target(subject_raw)
            if contextual_target is not None and (
                (not subject_raw and not resolved_target["target"])
                or _matches_contextual_subject(subject_raw, contextual_target["title"], str(contextual_target["target"] or ""))
            ):
                resolved_target = contextual_target
            return NavigationInteractionRequest(
                operation="click",
                label=label,
                title=resolved_target["title"],
                target=resolved_target["target"],
                open_strategy=resolved_target["open_strategy"],
            )

        fill_match = FILL_PREFIX.match(raw_message)
        if fill_match:
            body = str(fill_match.group(1) or "").strip()
            assignment_raw, subject_raw = _split_subject_from_tail(body)
            label, value = _split_fill_assignment(assignment_raw)
            if not label or not value:
                return None
            resolved_target = self._resolve_interaction_target(subject_raw)
            if contextual_target is not None and (
                (not subject_raw and not resolved_target["target"])
                or _matches_contextual_subject(subject_raw, contextual_target["title"], str(contextual_target["target"] or ""))
            ):
                resolved_target = contextual_target
            return NavigationInteractionRequest(
                operation="fill",
                label=label,
                value=value,
                title=resolved_target["title"],
                target=resolved_target["target"],
                open_strategy=resolved_target["open_strategy"],
            )

        return None

    def parse_workflow_clauses(self, message: str) -> tuple[str, ...] | None:
        raw_message = str(message or "").strip()
        if not raw_message:
            return None
        parts = [_clean_title(part) for part in WORKFLOW_SPLITTER.split(raw_message) if _clean_title(part)]
        if len(parts) < 2:
            return None
        return tuple(parts)

    def _read_payload(self) -> dict[str, Any]:
        if not self.storage_path.exists():
            return {"schema_version": 1, "items": []}
        try:
            return json.loads(self.storage_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"schema_version": 1, "items": []}

    def _write_payload(self, payload: dict[str, Any]) -> None:
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self.storage_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _read_preferences_payload(self) -> dict[str, Any]:
        if not self.preferences_path.exists():
            return {}
        try:
            return json.loads(self.preferences_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _write_preferences_payload(self, payload: dict[str, Any]) -> None:
        self.preferences_path.parent.mkdir(parents=True, exist_ok=True)
        self.preferences_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def _destination_from_item(self, item: Any) -> NavigationDestination | None:
        if not isinstance(item, dict):
            return None
        target = str(item.get("target") or "").strip()
        if not self._is_supported_url(target):
            return None
        aliases = tuple(
            str(alias).strip()
            for alias in (item.get("aliases") or [])
            if str(alias).strip()
        )
        return NavigationDestination(
            id=str(item.get("id") or "").strip(),
            type=str(item.get("type") or "web").strip() or "web",
            title=str(item.get("title") or "").strip(),
            aliases=aliases,
            target=target,
            open_strategy=str(item.get("open_strategy") or "browser_session").strip() or "browser_session",
            notes=str(item.get("notes") or "").strip(),
            status=str(item.get("status") or "active").strip() or "active",
        )

    def _match_score(self, normalized_query: str, normalized_candidate: str) -> int:
        if not normalized_candidate:
            return 0
        if normalized_query == normalized_candidate:
            return 1000 + len(normalized_candidate)
        if normalized_query.startswith(normalized_candidate + " "):
            return 900 + len(normalized_candidate)
        if re.search(rf"\b{re.escape(normalized_candidate)}\b", normalized_query):
            return 800 + len(normalized_candidate)
        return 0

    def _find_existing_index(
        self,
        items: list[dict[str, Any]],
        normalized_title: str,
        normalized_aliases: set[str],
        target: str,
    ) -> int | None:
        for index, item in enumerate(items):
            item_target = str(item.get("target") or "").strip()
            if item_target == target:
                return index

            item_id = _normalize(item.get("id") or "")
            if item_id and item_id == _slugify(normalized_title):
                return index

            item_title = _normalize(item.get("title") or "")
            if item_title and item_title == normalized_title:
                return index

            item_aliases = {
                _normalize(alias)
                for alias in (item.get("aliases") or [])
                if str(alias).strip()
            }
            if normalized_aliases and item_aliases.intersection(normalized_aliases):
                return index
        return None

    def _allocate_id(self, items: list[dict[str, Any]], title: str, target: str) -> str:
        base = _slugify(title) or _slugify(_default_title_for_target(target)) or "destination"
        existing_ids = {str(item.get("id") or "").strip() for item in items if isinstance(item, dict)}
        if base not in existing_ids:
            return base
        counter = 2
        while f"{base}_{counter}" in existing_ids:
            counter += 1
        return f"{base}_{counter}"

    def _is_supported_url(self, target: str) -> bool:
        parsed = urlparse(target)
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)

    def _resolve_interaction_target(self, subject: str) -> dict[str, Any]:
        cleaned_subject = _clean_title(subject)
        if not cleaned_subject:
            return {"title": "", "target": None, "open_strategy": "browser_session"}

        url_match = URL_PATTERN.search(cleaned_subject)
        if url_match:
            target = _clean_url(url_match.group(0))
            if self._is_supported_url(target):
                return {
                    "title": _default_title_for_target(target),
                    "target": target,
                    "open_strategy": "browser_session",
                }

        destination = self.resolve_open_target(cleaned_subject)
        if destination is not None:
            return {
                "title": destination.title or destination.id,
                "target": destination.target,
                "open_strategy": destination.open_strategy or "browser_session",
            }

        return {
            "title": cleaned_subject,
            "target": None,
            "open_strategy": "browser_session",
        }


def _merge_aliases(*groups: Any) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for alias in group:
            candidate = _clean_title(alias)
            if not candidate:
                continue
            normalized = _normalize(candidate)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            merged.append(candidate)
    return merged


QUESTION_OPENERS = (
    "co ",
    "có ",
    "gi ",
    "gì ",
    "nao ",
    "nào ",
    "what ",
    "which ",
    "latest ",
    "hot ",
    "trending ",
)
QUESTION_MARKERS = (
    "?",
    " khong",
    " ko",
    " hong",
    " nao",
    " gi ",
    " sao ",
    " what ",
    " which ",
)
TIME_SCOPE_MARKERS: dict[str, tuple[str, ...]] = {
    "today": (
        " hom nay ",
        " ngay hom nay ",
        " today ",
        " trong ngay ",
    ),
    "latest": (
        " moi nhat ",
        " latest ",
        " vua moi ",
        " moi ",
    ),
    "trending": (
        " trending ",
        " hot ",
        " dang hot ",
        " đang hot ",
        " dang len ",
        " đang lên ",
    ),
}
TOPIC_MARKERS: dict[str, tuple[str, ...]] = {
    "movies": (
        " phim ",
        " movie ",
        " anime ",
        " hoat hinh ",
        " hoạt hình ",
    ),
    "ai_news": (
        " tin ",
        " tin tuc ",
        " news ",
        " ai ",
        " ai agent ",
        " agent ",
    ),
    "groups": (
        " group ",
        " nhom ",
        " nhóm ",
        " cong dong ",
        " cộng đồng ",
    ),
    "articles": (
        " bai ",
        " bài ",
        " article ",
        " blog ",
        " post ",
    ),
    "links": (
        " link ",
        " url ",
    ),
}
CURRENT_PAGE_MARKERS = (
    " trang nay ",
    " trang hien tai ",
    " page nay ",
    " page hien tai ",
    " current page ",
    " web nay ",
    " web hien tai ",
)
LIVE_SEARCH_MARKERS = (
    " co ",
    " có ",
    " tim ",
    " tìm ",
    " xem ",
    " what ",
    " latest ",
)
RESULT_STYLE_MARKERS: dict[str, tuple[str, ...]] = {
    "list_new_items": (
        " co ",
        " có ",
        " nao ",
        " nào ",
        " gi ",
        " gì ",
    ),
    "summarize_updates": (
        " tom tat ",
        " tóm tắt ",
        " tong hop ",
        " tổng hợp ",
    ),
    "analyze_page": (
        " phan tich ",
        " phân tích ",
        " danh gia ",
        " đánh giá ",
    ),
}


def _parse_soft_web_question(
    raw_message: str,
    *,
    normalized_message: str,
    default_title: str,
    default_target: str,
    default_open_strategy: str,
) -> NavigationReadRequest | None:
    parsed = _parse_web_question(
        raw_message,
        normalized_message=normalized_message,
        default_target=default_target,
    )
    if not parsed.matched:
        return None
    contextual_target = str(default_target or "").strip()
    contextual_title = _clean_title(default_title) or (
        _default_title_for_target(contextual_target) if contextual_target else ""
    )
    if parsed.target_mode in {"current_page", "current_site"} and _is_external_http_url(contextual_target):
        return NavigationReadRequest(
            operation="analyze",
            title=contextual_title or "browser hien tai",
            target=contextual_target,
            open_strategy=str(default_open_strategy or "browser_session").strip() or "browser_session",
            question=parsed.question,
            topic=parsed.topic,
            time_scope=parsed.time_scope,
            scope=parsed.scope,
            target_mode=parsed.target_mode,
            response_mode=parsed.response_mode,
        )
    if parsed.target_mode != "web_search":
        return None
    return NavigationReadRequest(
        operation="analyze",
        title="ket qua tim kiem web",
        target=_build_live_search_url(parsed.search_query or raw_message),
        open_strategy="web_browser",
        question=parsed.question,
        topic=parsed.topic,
        time_scope=parsed.time_scope,
        scope=parsed.scope,
        target_mode=parsed.target_mode,
        response_mode=parsed.response_mode,
    )


def _looks_like_soft_web_question(raw_message: str, normalized_message: str) -> bool:
    if not normalized_message:
        return False
    lowered = normalized_message
    if not (
        raw_message.strip().endswith("?")
        or lowered.startswith(QUESTION_OPENERS)
        or any(marker in lowered for marker in QUESTION_MARKERS)
    ):
        return False
    padded = f" {lowered} "
    has_topic = any(marker in padded for markers in TOPIC_MARKERS.values() for marker in markers)
    has_recency = any(marker in padded for markers in TIME_SCOPE_MARKERS.values() for marker in markers)
    return has_topic and has_recency


def _looks_like_live_web_search_query(normalized_message: str) -> bool:
    padded = f" {normalized_message} "
    has_topic = any(marker in padded for markers in TOPIC_MARKERS.values() for marker in markers)
    has_recency = any(marker in padded for markers in TIME_SCOPE_MARKERS.values() for marker in markers)
    has_current_page_marker = any(marker in padded for marker in CURRENT_PAGE_MARKERS)
    return has_topic and has_recency and not has_current_page_marker


def _parse_web_question(
    raw_message: str,
    *,
    normalized_message: str,
    default_target: str,
) -> WebQuestionParseResult:
    question = str(raw_message or "").strip()
    if not question or not _looks_like_soft_web_question(raw_message, normalized_message):
        return WebQuestionParseResult()

    padded = f" {normalized_message} "
    topic = _pick_first_marker_key(padded, TOPIC_MARKERS)
    time_scope = _pick_first_marker_key(padded, TIME_SCOPE_MARKERS)
    response_mode = _pick_first_marker_key(padded, RESULT_STYLE_MARKERS) or "list_new_items"
    has_context_page = _is_external_http_url(default_target)
    has_current_page_marker = any(marker in padded for marker in CURRENT_PAGE_MARKERS)
    context_host = _normalized_host(default_target)

    if has_current_page_marker:
        scope = "current_page"
        target_mode = "current_page"
    elif has_context_page and topic == "movies" and _host_matches_topic_context(context_host, topic):
        scope = "current_page"
        target_mode = "current_page"
    elif has_context_page and topic in {"articles", "links"} and _host_matches_topic_context(context_host, topic):
        scope = "current_page"
        target_mode = "current_page"
    elif has_context_page and topic == "groups" and _host_matches_topic_context(context_host, topic):
        scope = "current_page"
        target_mode = "current_page"
    elif has_context_page and topic == "ai_news":
        scope = "web_search"
        target_mode = "web_search"
    elif has_context_page and response_mode in {"summarize_updates", "analyze_page"} and _host_supports_current_page_analysis(context_host):
        scope = "current_page"
        target_mode = "current_page"
    elif has_context_page and not _looks_like_live_web_search_query(normalized_message) and _host_supports_current_page_analysis(context_host):
        scope = "current_page"
        target_mode = "current_page"
    else:
        scope = "web_search"
        target_mode = "web_search"

    return WebQuestionParseResult(
        matched=True,
        topic=topic,
        time_scope=time_scope,
        scope=scope,
        search_query=_build_structured_search_query(question, topic=topic, time_scope=time_scope),
        target_mode=target_mode,
        response_mode=response_mode,
        question=question,
    )


def _pick_first_marker_key(padded_text: str, marker_map: dict[str, tuple[str, ...]]) -> str:
    for key, markers in marker_map.items():
        if any(marker in padded_text for marker in markers):
            return key
    return ""


def _build_structured_search_query(question: str, *, topic: str, time_scope: str) -> str:
    normalized_question = _normalize(question)
    topic_query_map = {
        "movies": "phim hoat hinh anime",
        "ai_news": "ai agent tin tuc",
        "groups": "group cong dong",
        "articles": "bai viet blog",
        "links": "link huu ich",
    }
    time_query_map = {
        "today": "hom nay",
        "latest": "moi nhat",
        "trending": "dang hot trending",
    }
    query_parts = [
        topic_query_map.get(topic, topic),
        time_query_map.get(time_scope, time_scope),
        normalized_question,
    ]
    return " ".join(part for part in query_parts if part).strip()


def _normalized_host(target: str) -> str:
    host = str(urlparse(str(target or "").strip()).netloc or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _host_matches_topic_context(host: str, topic: str) -> bool:
    if not host:
        return False
    if topic == "movies":
        return any(marker in host for marker in ("anime", "panda", "hh", "movie", "phim"))
    if topic == "groups":
        return any(marker in host for marker in ("facebook.com", "messenger.com"))
    if topic in {"articles", "links"}:
        return not any(
            marker in host
            for marker in ("facebook.com", "instagram.com", "tiktok.com", "x.com", "twitter.com")
        )
    return False


def _host_supports_current_page_analysis(host: str) -> bool:
    if not host:
        return False
    return not any(marker in host for marker in ("facebook.com", "instagram.com", "tiktok.com"))


def _is_external_http_url(value: str) -> bool:
    parsed = urlparse(str(value or "").strip())
    host = str(parsed.netloc or "").strip().lower().removeprefix("www.")
    if parsed.scheme not in {"http", "https"} or not host:
        return False
    return host not in {"127.0.0.1", "localhost"}


def _build_live_search_url(query: str) -> str:
    # HTML lite SERP — works with server-side fetch; main duckduckgo.com is JS-heavy and often empty for urllib.
    return f"https://html.duckduckgo.com/html/?q={quote_plus(str(query or '').strip())}"


def _looks_like_save_request(normalized_message: str) -> bool:
    if not normalized_message:
        return False
    return any(normalized_message.startswith(prefix) for prefix in SAVE_INTENT_PREFIXES + SAVE_VERB_PREFIXES)


_PREFERRED_SITE_MARKERS = (
    "uu tien",
    "ưu tiên",
    "thuong dung",
    "thường dùng",
    "hay dung",
    "hay vao",
    "hay vào",
    "mac dinh",
    "mặc định",
)


def _preferred_site_key_from_message(normalized_message: str) -> str:
    for key in (
        "facebook",
        "fb",
        "gmail",
        "email",
        "drive",
        "google drive",
        "docs",
        "google docs",
        "messenger",
        "youtube",
        "chatgpt",
        "zalo",
    ):
        if re.search(rf"\b{re.escape(_normalize(key))}\b", normalized_message):
            if key == "fb":
                return "facebook"
            if key == "email":
                return "gmail"
            return key
    return ""


def _extract_save_inline_title(raw_text: str) -> str:
    text = str(raw_text or "").strip()
    if not text:
        return ""
    match = SAVE_INLINE_TITLE_PATTERN.search(text)
    if match is None:
        return ""
    title = _clean_title(match.group(1))
    if _normalize(title) in SAVE_TARGET_HINTS:
        return ""
    return title


def _clean_url(url: str) -> str:
    return str(url or "").strip().rstrip("`'\"),.;!?]")


def _clean_title(title: Any) -> str:
    cleaned = str(title or "").strip().strip("`'\"")
    return re.sub(r"\s+", " ", cleaned).strip()


def _split_subject_from_tail(text: str) -> tuple[str, str]:
    raw_text = str(text or "").strip()
    if not raw_text:
        return "", ""
    last_match = None
    for match in SUBJECT_SPLITTER.finditer(raw_text):
        last_match = match
    if last_match is None:
        return raw_text, ""
    return raw_text[: last_match.start()].strip(), raw_text[last_match.end() :].strip()


def _split_fill_assignment(text: str) -> tuple[str, str]:
    raw_text = str(text or "").strip()
    if not raw_text:
        return "", ""
    for splitter in FILL_VALUE_SPLITTERS:
        match = splitter.search(raw_text)
        if match is None:
            continue
        label = _clean_title(raw_text[: match.start()])
        value = str(raw_text[match.end() :]).strip().strip("`")
        if label and value:
            return label, value
    return "", ""


def _default_title_for_target(target: str) -> str:
    parsed = urlparse(target)
    host = str(parsed.netloc or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host or target


def _build_contextual_target(
    *,
    default_title: str,
    default_target: str | None,
    default_open_strategy: str,
) -> dict[str, Any] | None:
    target = str(default_target or "").strip() or None
    title = _clean_title(default_title) or (_default_title_for_target(target) if target else "")
    if not title and not target:
        return None
    return {
        "title": title or "browser hien tai",
        "target": target,
        "open_strategy": str(default_open_strategy or "browser_session").strip() or "browser_session",
    }


def _matches_contextual_subject(subject: str, default_title: str, default_target: str) -> bool:
    normalized_subject = _normalize(subject)
    if not normalized_subject:
        return True
    aliases = {
        "trang nay",
        "trang hien tai",
        "page nay",
        "page hien tai",
        "current page",
        "hien tai",
    }
    cleaned_title = _clean_title(default_title)
    if cleaned_title:
        aliases.add(_normalize(cleaned_title))
    cleaned_target = str(default_target or "").strip()
    if cleaned_target:
        host = str(urlparse(cleaned_target).netloc or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]
        if host:
            aliases.add(_normalize(host))
            if "." in host:
                aliases.add(_normalize(host.split(".", 1)[0]))
            aliases.add(_normalize(_default_title_for_target(cleaned_target)))
    aliases.discard("")
    return normalized_subject in aliases


def _slugify(text: Any) -> str:
    normalized = _normalize(text)
    slug = re.sub(r"[^a-z0-9]+", "_", normalized).strip("_")
    return slug[:80]


def _normalize(text: Any) -> str:
    lowered = str(text or "").lower().strip()
    folded = unicodedata.normalize("NFKD", lowered)
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    compact = re.sub(r"\s+", " ", plain)
    return compact.strip()
