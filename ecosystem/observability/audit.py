from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def write_action_audit_record(
    *,
    records_dir: Path,
    module_name: str,
    workflow: str,
    record_id: str,
    recorded_at: str,
    payload: dict[str, Any],
    risk_class: str,
) -> tuple[dict[str, Any], Path]:
    resolved_payload = dict(payload)
    updated_at = str(resolved_payload.get("updated_at") or recorded_at)
    context_pack = (
        dict(resolved_payload.get("context_pack") or {})
        if isinstance(resolved_payload.get("context_pack"), dict)
        else {}
    )
    artifacts = [dict(item) for item in list(resolved_payload.get("artifacts") or []) if isinstance(item, dict)]
    scope = dict(context_pack.get("scope") or {})
    counts_by_source = dict(context_pack.get("counts_by_source") or _count_by_key(artifacts, "source"))
    counts_by_type = dict(context_pack.get("counts_by_type") or _count_by_key(artifacts, "artifact_type"))
    citations = [
        {
            "artifact_id": str(item.get("artifact_id") or "").strip(),
            "artifact_type": str(item.get("artifact_type") or "").strip(),
            "label": str(item.get("label") or "").strip(),
            "url": str(item.get("url") or "").strip(),
        }
        for item in list(context_pack.get("citations") or [])[:5]
        if isinstance(item, dict)
    ]
    confirmation_required = bool(resolved_payload.get("confirmation_required"))
    confirmed = bool(resolved_payload.get("confirmed"))
    confirmation_state = "not_required"
    if confirmation_required:
        confirmation_state = "pending"
    elif confirmed:
        confirmation_state = "confirmed"
    record = {
        "record_id": record_id,
        "module": str(module_name or "").strip(),
        "workflow": str(workflow or "").strip(),
        "status": str(resolved_payload.get("status") or "unknown").strip(),
        "detail": str(resolved_payload.get("detail") or "").strip(),
        "risk_class": str(risk_class or "").strip() or "unknown",
        "recorded_at": recorded_at,
        "updated_at": updated_at,
        "scope": scope,
        "confirmation": {
            "required": confirmation_required,
            "confirmed": confirmed,
            "state": confirmation_state,
        },
        "evidence": {
            "artifact_count": int(context_pack.get("artifact_count") or len(artifacts)),
            "counts_by_source": counts_by_source,
            "counts_by_type": counts_by_type,
            "citations": citations,
        },
        "context_summary": {
            "workflow": str(context_pack.get("workflow") or workflow).strip(),
            "status": str(context_pack.get("status") or resolved_payload.get("status") or "unknown").strip(),
            "summary": str(context_pack.get("summary") or "").strip(),
            "recommendations": [
                str(item).strip()
                for item in list(context_pack.get("recommendations") or [])
                if str(item).strip()
            ],
        },
        "payload": resolved_payload,
    }
    records_dir.mkdir(parents=True, exist_ok=True)
    path = records_dir / f"{record_id}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record, path


def _count_by_key(items: list[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        token = str(item.get(key) or "unknown").strip() or "unknown"
        counts[token] = int(counts.get(token) or 0) + 1
    return counts


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
