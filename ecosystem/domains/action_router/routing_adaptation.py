"""Lightweight chat routing adaptation: learn recurring entry_module from completed turns.

No external models — counts per normalized message bucket. Conservative overrides only
when the router was in fallback/general and history strongly disagrees.
"""

from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings

from .entry_router import EntryRouterResult
from .preflight_lite import PreflightLite

_PROFILE_VERSION = 1
_MAX_BUCKETS = 4000
_MAX_KEY_LEN = 160
_MIN_SAMPLES_OVERRIDE = 3
_MIN_MARGIN = 2
_REINFORCE_AFTER = 2
_CONF_BOOST = 0.08
_OVERRIDE_CONF = 0.62

_lock = threading.Lock()


def _normalize_bucket_key(text: str) -> str:
    lowered = str(text or "").strip().lower()
    folded = unicodedata.normalize("NFKD", lowered)
    plain = "".join(ch for ch in folded if not unicodedata.combining(ch))
    compact = re.sub(r"\s+", " ", plain).strip()
    if len(compact) > _MAX_KEY_LEN:
        compact = compact[:_MAX_KEY_LEN]
    return compact


def _profile_path() -> Path:
    return Path(get_settings().state_dir) / "chat_routing_profile.json"


def _load_profile() -> dict[str, Any]:
    path = _profile_path()
    if not path.exists():
        return {"version": _PROFILE_VERSION, "updated_at": "", "buckets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {"version": _PROFILE_VERSION, "updated_at": "", "buckets": {}}
    if not isinstance(data, dict) or not isinstance(data.get("buckets"), dict):
        return {"version": _PROFILE_VERSION, "updated_at": "", "buckets": {}}
    data.setdefault("version", _PROFILE_VERSION)
    return data


def _save_profile(data: dict[str, Any]) -> None:
    path = _profile_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    payload = {
        "version": int(data.get("version") or _PROFILE_VERSION),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "buckets": data.get("buckets") or {},
    }
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _prune_buckets(buckets: dict[str, Any]) -> None:
    if len(buckets) <= _MAX_BUCKETS:
        return
    scored = []
    for key, bucket in buckets.items():
        if not isinstance(bucket, dict):
            continue
        n = int(bucket.get("n") or 0)
        scored.append((n, key))
    scored.sort(key=lambda x: x[0])
    drop = len(buckets) - _MAX_BUCKETS + 200
    for _, key in scored[: max(0, drop)]:
        buckets.pop(key, None)


def record_routing_outcome(
    *,
    message: str,
    entry_module: str | None,
    action_surface: str | None,
    session_id: str | None = None,
) -> None:
    """Call after a turn completes — updates local routing profile (best-effort)."""
    key = _normalize_bucket_key(message)
    if len(key) < 3:
        return
    em = str(entry_module or "general").strip() or "general"
    surf = str(action_surface or "chat").strip() or "chat"
    sid = str(session_id or "default").strip() or "default"
    composite_key = f"{sid}::{key}" if sid != "default" else key

    with _lock:
        data = _load_profile()
        buckets: dict[str, Any] = dict(data.get("buckets") or {})
        bucket = buckets.get(composite_key)
        if not isinstance(bucket, dict):
            bucket = {"counts": {}, "surfaces": {}, "n": 0}
        counts: dict[str, int] = dict(bucket.get("counts") or {})
        surfaces: dict[str, int] = dict(bucket.get("surfaces") or {})
        counts[em] = int(counts.get(em) or 0) + 1
        surfaces[surf] = int(surfaces.get(surf) or 0) + 1
        n = int(bucket.get("n") or 0) + 1
        buckets[composite_key] = {
            "counts": counts,
            "surfaces": surfaces,
            "n": n,
            "last_entry": em,
            "last_surface": surf,
        }
        _prune_buckets(buckets)
        data["buckets"] = buckets
        try:
            _save_profile(data)
        except OSError:
            pass


def apply_history_bias_to_entry(
    result: EntryRouterResult,
    message: str,
    preflight: PreflightLite,
    session_id: str | None = None,
) -> EntryRouterResult:
    """Nudge entry module using stored counts (session-scoped bucket when session != default)."""
    if preflight.pending_desktop_confirm_reply or preflight.pending_office_confirmation:
        return result
    key = _normalize_bucket_key(message)
    if len(key) < 3:
        return result
    sid = str(session_id or "").strip() or "default"
    with _lock:
        data = _load_profile()
        buckets: dict[str, Any] = dict(data.get("buckets") or {})

    lookup_keys = [f"{sid}::{key}", key] if sid != "default" else [key]
    bucket: dict[str, Any] | None = None
    for ck in lookup_keys:
        b = buckets.get(ck)
        if isinstance(b, dict):
            bucket = b
            break
    if not isinstance(bucket, dict):
        return result

    counts: dict[str, int] = {str(k): int(v) for k, v in (bucket.get("counts") or {}).items() if int(v) > 0}
    if not counts:
        return result
    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)
    dominant, dom_n = ranked[0]
    second_n = ranked[1][1] if len(ranked) > 1 else 0
    total = int(bucket.get("n") or 0)

    if dominant == result.entry_module and dom_n >= _REINFORCE_AFTER and total >= _REINFORCE_AFTER:
        new_conf = min(1.0, result.confidence + _CONF_BOOST)
        return EntryRouterResult(
            entry_module=result.entry_module,
            confidence=new_conf,
            reason=f"{result.reason}|learned_reinforce",
            fallback=result.fallback,
        )

    if (
        dom_n >= _MIN_SAMPLES_OVERRIDE
        and (dom_n - second_n) >= _MIN_MARGIN
        and dominant != "general"
        and (result.fallback or result.entry_module == "general")
        and result.entry_module != dominant
    ):
        return EntryRouterResult(
            entry_module=dominant,
            confidence=_OVERRIDE_CONF,
            reason="learned_history_override",
            fallback=False,
        )

    return result


def routing_profile_stats() -> dict[str, Any]:
    """Read-only snapshot for tools/tests."""
    with _lock:
        data = _load_profile()
    buckets = data.get("buckets") or {}
    return {
        "path": str(_profile_path()),
        "bucket_count": len(buckets) if isinstance(buckets, dict) else 0,
        "updated_at": data.get("updated_at"),
        "version": data.get("version"),
    }
