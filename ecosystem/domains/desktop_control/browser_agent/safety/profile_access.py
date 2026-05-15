from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ecosystem.config import get_settings
from ecosystem.observability.audit import utc_now, write_action_audit_record

from ..schemas.session_schema import BrowserProfileSettings
from .sensitive_data import redact_sensitive_data


@dataclass
class BrowserProfileAccessDecision:
    allowed: bool
    requires_confirmation: bool
    reason: str
    sanitized_profile: dict[str, Any]
    audit_record_path: str = ""


def profile_uses_authenticated_state(profile: BrowserProfileSettings) -> bool:
    return any(
        str(value or "").strip()
        for value in (
            profile.user_data_dir,
            profile.profile_directory,
            profile.storage_state,
        )
    )


def evaluate_profile_access(
    profile: BrowserProfileSettings,
    *,
    user_confirmed: bool,
    workflow: str = "browser_profile_access",
    audit_records_dir: Path | None = None,
) -> BrowserProfileAccessDecision:
    sanitized = sanitize_profile_for_audit(profile)
    if not profile_uses_authenticated_state(profile):
        return BrowserProfileAccessDecision(
            allowed=True,
            requires_confirmation=False,
            reason="no_authenticated_profile",
            sanitized_profile=sanitized,
        )
    if not user_confirmed:
        return BrowserProfileAccessDecision(
            allowed=False,
            requires_confirmation=True,
            reason="profile_confirmation_required",
            sanitized_profile=sanitized,
        )
    audit_path = write_profile_access_audit(profile, workflow=workflow, records_dir=audit_records_dir)
    return BrowserProfileAccessDecision(
        allowed=True,
        requires_confirmation=True,
        reason="confirmed",
        sanitized_profile=sanitized,
        audit_record_path=str(audit_path),
    )


def sanitize_profile_for_audit(profile: BrowserProfileSettings) -> dict[str, Any]:
    payload = profile.model_dump()
    for key in ("user_data_dir", "profile_directory", "storage_state", "proxy"):
        value = str(payload.get(key) or "").strip()
        if value:
            payload[key] = {
                "redacted": True,
                "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest()[:16],
                "basename": Path(value).name,
            }
    return redact_sensitive_data(payload)


def write_profile_access_audit(
    profile: BrowserProfileSettings,
    *,
    workflow: str = "browser_profile_access",
    records_dir: Path | None = None,
) -> Path:
    settings = get_settings()
    recorded_at = utc_now()
    record_id = f"browser-profile-{hashlib.sha256(recorded_at.encode('utf-8')).hexdigest()[:16]}"
    _, path = write_action_audit_record(
        records_dir=records_dir or settings.state_dir / "action_audit" / "browser_profile",
        module_name="browser_agent",
        workflow=workflow,
        record_id=record_id,
        recorded_at=recorded_at,
        risk_class="external_side_effect",
        payload={
            "status": "completed",
            "detail": "Authenticated browser profile access was confirmed.",
            "confirmation_required": True,
            "confirmed": True,
            "context_pack": {
                "workflow": workflow,
                "status": "completed",
                "summary": "Browser profile/storage state access approved for this workflow.",
                "artifact_count": 0,
            },
            "profile": sanitize_profile_for_audit(profile),
        },
    )
    return path
