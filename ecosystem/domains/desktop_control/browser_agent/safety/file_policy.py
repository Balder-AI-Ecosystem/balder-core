from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

BrowserFileOperation = Literal["read", "upload", "download", "write", "replace"]

BLOCKED_FILE_EXTENSIONS = {
    ".bat",
    ".cmd",
    ".com",
    ".dll",
    ".exe",
    ".msi",
    ".ps1",
    ".scr",
    ".vbs",
}

SIDE_EFFECT_FILE_OPERATIONS = {"upload", "download", "write", "replace"}


@dataclass(frozen=True)
class BrowserFileAccessRequest:
    operation: BrowserFileOperation
    path: str
    allowed_roots: list[str | Path] = field(default_factory=list)
    downloads_path: str | Path | None = None
    allowed_extensions: list[str] = field(default_factory=list)
    max_bytes: int | None = None
    user_confirmed: bool = False


@dataclass(frozen=True)
class BrowserFileAccessDecision:
    allowed: bool
    requires_confirmation: bool
    reason: str
    resolved_path: str = ""
    sanitized_path: str = ""
    risk_class: str = "read_only"

    def to_evidence(self) -> dict[str, object]:
        return {
            "reason": self.reason,
            "path": self.sanitized_path,
            "risk_class": self.risk_class,
            "requires_confirmation": self.requires_confirmation,
        }


def evaluate_browser_file_access(request: BrowserFileAccessRequest) -> BrowserFileAccessDecision:
    operation = str(request.operation or "").strip().lower()
    risk_class = "external_side_effect" if operation in SIDE_EFFECT_FILE_OPERATIONS else "read_only"
    requires_confirmation = operation in SIDE_EFFECT_FILE_OPERATIONS

    if operation not in {"read", "upload", "download", "write", "replace"}:
        return _decision(False, requires_confirmation, "unsupported_operation", request.path, risk_class)

    if not str(request.path or "").strip():
        return _decision(False, requires_confirmation, "missing_path", request.path, risk_class)

    target_path = Path(request.path).expanduser().resolve(strict=False)
    sanitized_path = sanitize_path_for_evidence(target_path)
    allowed_roots = _resolve_allowed_roots(request)
    if not allowed_roots:
        return BrowserFileAccessDecision(
            allowed=False,
            requires_confirmation=requires_confirmation,
            reason="missing_allowed_root",
            resolved_path=str(target_path),
            sanitized_path=sanitized_path,
            risk_class=risk_class,
        )

    scope_path = target_path.parent if operation in {"download", "write", "replace"} else target_path
    if operation in {"download", "write", "replace"} and target_path.suffix:
        scope_path = target_path.parent
    if not any(_is_relative_to(scope_path, root) for root in allowed_roots):
        return BrowserFileAccessDecision(
            allowed=False,
            requires_confirmation=requires_confirmation,
            reason="outside_allowed_roots",
            resolved_path=str(target_path),
            sanitized_path=sanitized_path,
            risk_class=risk_class,
        )

    extension = target_path.suffix.lower()
    if extension in BLOCKED_FILE_EXTENSIONS:
        return BrowserFileAccessDecision(
            allowed=False,
            requires_confirmation=requires_confirmation,
            reason="blocked_extension",
            resolved_path=str(target_path),
            sanitized_path=sanitized_path,
            risk_class=risk_class,
        )

    allowed_extensions = _normalize_extensions(request.allowed_extensions)
    if allowed_extensions and extension not in allowed_extensions:
        return BrowserFileAccessDecision(
            allowed=False,
            requires_confirmation=requires_confirmation,
            reason="extension_not_allowed",
            resolved_path=str(target_path),
            sanitized_path=sanitized_path,
            risk_class=risk_class,
        )

    if operation in {"read", "upload"}:
        if not target_path.exists():
            return BrowserFileAccessDecision(
                allowed=False,
                requires_confirmation=requires_confirmation,
                reason="file_not_found",
                resolved_path=str(target_path),
                sanitized_path=sanitized_path,
                risk_class=risk_class,
            )
        if not target_path.is_file():
            return BrowserFileAccessDecision(
                allowed=False,
                requires_confirmation=requires_confirmation,
                reason="not_a_file",
                resolved_path=str(target_path),
                sanitized_path=sanitized_path,
                risk_class=risk_class,
            )
        if request.max_bytes is not None and target_path.stat().st_size > int(request.max_bytes):
            return BrowserFileAccessDecision(
                allowed=False,
                requires_confirmation=requires_confirmation,
                reason="file_too_large",
                resolved_path=str(target_path),
                sanitized_path=sanitized_path,
                risk_class=risk_class,
            )

    if requires_confirmation and not request.user_confirmed:
        return BrowserFileAccessDecision(
            allowed=False,
            requires_confirmation=True,
            reason="confirmation_required",
            resolved_path=str(target_path),
            sanitized_path=sanitized_path,
            risk_class=risk_class,
        )

    return BrowserFileAccessDecision(
        allowed=True,
        requires_confirmation=requires_confirmation,
        reason="allowed",
        resolved_path=str(target_path),
        sanitized_path=sanitized_path,
        risk_class=risk_class,
    )


def sanitize_path_for_evidence(path: str | Path) -> str:
    raw = str(path or "")
    resolved = Path(raw).expanduser()
    digest = hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:12]
    suffix = resolved.suffix.lower()
    name = resolved.name or "[path]"
    return f"{name}:{digest}{suffix}"


def _resolve_allowed_roots(request: BrowserFileAccessRequest) -> list[Path]:
    roots: list[str | Path] = list(request.allowed_roots or [])
    if request.downloads_path:
        roots.append(request.downloads_path)
    resolved: list[Path] = []
    for root in roots:
        raw = str(root or "").strip()
        if not raw:
            continue
        resolved.append(Path(raw).expanduser().resolve(strict=False))
    return resolved


def _normalize_extensions(values: list[str]) -> set[str]:
    normalized: set[str] = set()
    for value in values or []:
        ext = str(value or "").strip().lower()
        if not ext:
            continue
        normalized.add(ext if ext.startswith(".") else f".{ext}")
    return normalized


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=False).relative_to(root.resolve(strict=False))
        return True
    except ValueError:
        return False


def _decision(
    allowed: bool,
    requires_confirmation: bool,
    reason: str,
    path: str,
    risk_class: str,
) -> BrowserFileAccessDecision:
    resolved = str(Path(path or "").expanduser().resolve(strict=False)) if path else ""
    return BrowserFileAccessDecision(
        allowed=allowed,
        requires_confirmation=requires_confirmation,
        reason=reason,
        resolved_path=resolved,
        sanitized_path=sanitize_path_for_evidence(resolved) if resolved else "",
        risk_class=risk_class,
    )
