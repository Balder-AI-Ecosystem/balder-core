from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings


def record_belief_calibration_event(
    *,
    belief_summary: dict[str, Any] | None,
    belief_policy_summary: dict[str, Any] | None,
    belief_policy_analytics: dict[str, Any] | None,
    session_id: str | None,
    action: str,
    control_mode: str,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    target_state_dir = Path(state_dir or get_settings().state_dir)
    target_state_dir.mkdir(parents=True, exist_ok=True)
    event_path = target_state_dir / "belief_reliability_events.jsonl"
    aggregate_path = target_state_dir / "belief_reliability_summary.json"

    event = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id or "default",
        "task_type": str((belief_summary or {}).get("task_type") or "unknown").strip() or "unknown",
        "action": str(action or "").strip(),
        "control_mode": str(control_mode or "").strip() or "chat",
        "belief_action": str((belief_policy_summary or {}).get("belief_action") or "continue").strip() or "continue",
        "runtime_action_family": str((belief_policy_summary or {}).get("runtime_action_family") or "continue").strip() or "continue",
        "aligned": bool((belief_policy_summary or {}).get("aligned", False)),
        "mismatch_kind": (belief_policy_analytics or {}).get("mismatch_kind"),
        "observation_sources": [
            str(item.get("source") or "").strip()
            for item in list((belief_summary or {}).get("observations") or [])
            if isinstance(item, dict) and str(item.get("source") or "").strip()
        ],
    }
    with event_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")

    aggregate = _load_json(aggregate_path)
    updated = _update_calibration_summary(aggregate, event)
    aggregate_path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"event_path": str(event_path), "summary_path": str(aggregate_path), "event": event}


def _update_calibration_summary(summary: dict[str, Any] | None, event: dict[str, Any]) -> dict[str, Any]:
    payload = dict(summary or {})
    by_source = dict(payload.get("by_source") or {})
    total_events = int(payload.get("total_events") or 0) + 1
    aligned = bool(event.get("aligned", False))
    for source in list(event.get("observation_sources") or []):
        bucket = dict(by_source.get(source) or {})
        bucket["events"] = int(bucket.get("events") or 0) + 1
        bucket["aligned"] = int(bucket.get("aligned") or 0) + (1 if aligned else 0)
        bucket["mismatches"] = int(bucket.get("mismatches") or 0) + (0 if aligned else 1)
        by_source[source] = bucket
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    payload["total_events"] = total_events
    payload["aligned_events"] = int(payload.get("aligned_events") or 0) + (1 if aligned else 0)
    payload["mismatch_events"] = int(payload.get("mismatch_events") or 0) + (0 if aligned else 1)
    payload["by_source"] = by_source
    return payload


def _load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}