from __future__ import annotations

import json
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.kernel.utils.text import normalize_compact_text


_CORRECTION_MARKERS = (
    "route sai",
    "router sai",
    "routing sai",
    "sai roi",
    "sai rồi",
    "tra loi sai",
    "trả lời sai",
    "khong dung",
    "không đúng",
    "nham route",
    "nhầm route",
    "bi sai",
    "bị sai",
)

_EXPECTED_SURFACE_MARKERS = {
    "office": (
        "office",
        "gmail",
        "google drive",
        "drive",
        "google docs",
        "word",
        "email",
        "mail",
        "tai lieu",
        "tài liệu",
    ),
    "web": (
        "web",
        "browser",
        "trinh duyet",
        "trình duyệt",
        "internet",
        "search",
        "tim tren mang",
        "tìm trên mạng",
        "duyet web",
        "duyệt web",
    ),
    "desktop": (
        "desktop",
        "may local",
        "máy local",
        "may tinh",
        "máy tính",
        "file local",
        "ung dung",
        "ứng dụng",
    ),
    "chat": (
        "chat thuong",
        "chat thường",
        "noi chuyen",
        "nói chuyện",
        "khong action",
        "không action",
    ),
}


@dataclass(frozen=True)
class RouterCorrection:
    incident_id: str
    original_message: str
    correction_message: str
    expected_action_surface: str
    actual_action_surface: str
    actual_intent: str
    actual_action: str
    routing_source: str
    session_id: str
    status: str


def normalize_router_text(value: str) -> str:
    return normalize_compact_text(value)


def router_self_repair_dir(state_dir: Path) -> Path:
    return Path(state_dir) / "router_self_repair"


def detect_router_correction(
    message: str,
    prior_turns: list[dict[str, Any]],
    *,
    session_id: str | None = None,
) -> RouterCorrection | None:
    normalized = normalize_router_text(message)
    if not any(marker in normalized for marker in _CORRECTION_MARKERS):
        return None

    expected_surface = _extract_expected_surface(normalized)
    if not expected_surface:
        expected_surface = "unknown"

    last_assistant_index = None
    for index in range(len(prior_turns) - 1, -1, -1):
        if str(prior_turns[index].get("role") or "") == "assistant":
            last_assistant_index = index
            break
    if last_assistant_index is None:
        return None

    original_message = ""
    for index in range(last_assistant_index - 1, -1, -1):
        item = prior_turns[index]
        if str(item.get("role") or "") == "user":
            original_message = str(item.get("content") or "").strip()
            break
    if not original_message:
        return None

    meta = dict(prior_turns[last_assistant_index].get("meta") or {})
    actual_surface = str(meta.get("action_surface") or "chat").strip() or "chat"
    return RouterCorrection(
        incident_id=f"router-repair-{uuid.uuid4().hex[:12]}",
        original_message=original_message,
        correction_message=str(message or "").strip(),
        expected_action_surface=expected_surface,
        actual_action_surface=actual_surface,
        actual_intent=str(meta.get("intent") or "").strip(),
        actual_action=str(meta.get("action") or "").strip(),
        routing_source=str(meta.get("routing_source") or "").strip(),
        session_id=session_id or str(meta.get("session_id") or "default"),
        status="learned_override" if expected_surface != "unknown" else "needs_triage",
    )


def record_router_correction(state_dir: Path, correction: RouterCorrection) -> dict[str, Any]:
    base = router_self_repair_dir(Path(state_dir))
    base.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).isoformat()
    payload = {
        **asdict(correction),
        "created_at": now,
        "normalized_message": normalize_router_text(correction.original_message),
    }
    _append_jsonl(base / "incidents.jsonl", payload)
    _append_jsonl(
        base / "regressions.jsonl",
        {
            "case_id": correction.incident_id,
            "input": correction.original_message,
            "expected_action_surface": correction.expected_action_surface,
            "actual_action_surface": correction.actual_action_surface,
            "actual_intent": correction.actual_intent,
            "actual_action": correction.actual_action,
            "status": correction.status,
            "created_at": now,
        },
    )
    if correction.expected_action_surface in {"chat", "web", "office", "desktop"}:
        overrides = _read_json(base / "overrides.json", {"items": []})
        items = [dict(item) for item in list(overrides.get("items") or []) if isinstance(item, dict)]
        normalized = normalize_router_text(correction.original_message)
        items = [item for item in items if str(item.get("normalized_message") or "") != normalized]
        items.append(
            {
                "normalized_message": normalized,
                "original_message": correction.original_message,
                "expected_action_surface": correction.expected_action_surface,
                "learned_from": correction.incident_id,
                "created_at": now,
                "enabled": True,
            }
        )
        _write_json(base / "overrides.json", {"updated_at": now, "items": items[-200:]})
    return payload


def lookup_router_surface_override(state_dir: Path, message: str) -> dict[str, Any] | None:
    normalized = normalize_router_text(message)
    if not normalized:
        return None
    payload = _read_json(router_self_repair_dir(Path(state_dir)) / "overrides.json", {"items": []})
    for item in reversed(list(payload.get("items") or [])):
        if not isinstance(item, dict):
            continue
        if not bool(item.get("enabled", True)):
            continue
        if str(item.get("normalized_message") or "") == normalized:
            surface = str(item.get("expected_action_surface") or "").strip().lower()
            if surface in {"chat", "web", "office", "desktop"}:
                return dict(item)
    return None


def router_correction_response(correction: RouterCorrection, incident_path: Path) -> str:
    if correction.expected_action_surface == "unknown":
        return (
            "Da ghi nhan router sai, nhung chua xac dinh route dung. "
            "Hay noi ro: `phai la chat thuong`, `phai la web/browser`, `phai la office`, hoac `phai la desktop/action`."
        )
    return (
        "Da ghi nhan router sai va tao override an toan cho cau vua bi sai.\n"
        f"- Cau goc: {correction.original_message}\n"
        f"- Route cu: {correction.actual_action_surface or 'unknown'}"
        f" / {correction.actual_intent or 'unknown'}\n"
        f"- Route dung user bao: {correction.expected_action_surface}\n"
        f"- Incident store: {incident_path}"
    )


def _extract_expected_surface(normalized_message: str) -> str:
    expected_context = normalized_message
    match = re.search(r"(phai|phải|dung|dùng|la|là|sang|qua)\s+(?P<tail>.+)$", normalized_message)
    if match is not None:
        expected_context = match.group("tail")
    for surface, markers in _EXPECTED_SURFACE_MARKERS.items():
        if any(marker in expected_context for marker in markers):
            return surface
    for surface, markers in _EXPECTED_SURFACE_MARKERS.items():
        if any(marker in normalized_message for marker in markers):
            return surface
    return ""


def _append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True) + "\n")


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return dict(default)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return dict(default)
    return payload if isinstance(payload, dict) else dict(default)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
