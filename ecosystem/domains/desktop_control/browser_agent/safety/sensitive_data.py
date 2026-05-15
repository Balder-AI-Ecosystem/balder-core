from __future__ import annotations

from typing import Any

SENSITIVE_KEYS = {
    "password",
    "passcode",
    "token",
    "api_key",
    "apikey",
    "secret",
    "authorization",
    "cookie",
    "session",
    "otp",
    "2fa",
    "credit_card",
    "card_number",
    "cvv",
    "ssn",
}


def is_sensitive_key(key: str) -> bool:
    normalized = str(key or "").strip().lower().replace("-", "_")
    return any(token in normalized for token in SENSITIVE_KEYS)


def redact_sensitive_value(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ""
    return "[REDACTED]"


def redact_sensitive_data(payload: Any, *, force_keys: set[str] | None = None) -> Any:
    forced = {str(item).strip().lower() for item in (force_keys or set()) if str(item).strip()}
    if isinstance(payload, dict):
        out: dict[str, Any] = {}
        for key, value in payload.items():
            key_text = str(key)
            if key_text.lower() in forced or is_sensitive_key(key_text):
                out[key] = redact_sensitive_value(value)
            else:
                out[key] = redact_sensitive_data(value, force_keys=force_keys)
        return out
    if isinstance(payload, list):
        return [redact_sensitive_data(item, force_keys=force_keys) for item in payload]
    return payload


def strip_sensitive_text(text: str, *, sensitive_values: list[str] | None = None) -> str:
    output = str(text or "")
    for value in sensitive_values or []:
        needle = str(value or "")
        if needle:
            output = output.replace(needle, "[REDACTED]")
    return output
