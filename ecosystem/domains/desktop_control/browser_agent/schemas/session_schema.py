from __future__ import annotations

import re
import urllib.parse
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

VisionMode = Literal["auto", "true", "false"]


def _normalize_domain_pattern(value: str) -> str:
    return str(value or "").strip().lower()


def _is_forbidden_wildcard(pattern: str) -> bool:
    if pattern in {"*", "*.*", ".*"}:
        return True
    if pattern.startswith("*."):
        remainder = pattern[2:]
        return "." not in remainder
    return False


def _host_from_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    host = parsed.netloc or parsed.path
    host = host.split("@")[-1].split(":")[0].strip().lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _domain_matches(host: str, pattern: str) -> bool:
    host = _host_from_url(host)
    pattern = _normalize_domain_pattern(pattern)
    if not host or not pattern or _is_forbidden_wildcard(pattern):
        return False
    if pattern.startswith("*."):
        suffix = pattern[2:]
        return host == suffix or host.endswith(f".{suffix}")
    return host == pattern or host.endswith(f".{pattern}")


class BrowserDomainPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_domains: list[str] = Field(default_factory=list)
    prohibited_domains: list[str] = Field(default_factory=list)

    @field_validator("allowed_domains", "prohibited_domains")
    @classmethod
    def validate_domain_patterns(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for raw in values:
            value = _normalize_domain_pattern(raw)
            if not value:
                continue
            if _is_forbidden_wildcard(value):
                raise ValueError(f"unsafe wildcard domain policy is not allowed: {raw}")
            normalized.append(value)
        return normalized

    def is_allowed(self, url: str) -> bool:
        host = _host_from_url(url)
        if not host:
            return False
        if any(_domain_matches(host, pattern) for pattern in self.prohibited_domains):
            return False
        if not self.allowed_domains:
            return True
        return any(_domain_matches(host, pattern) for pattern in self.allowed_domains)


class BrowserProfileSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    cdp_url: str = ""
    headless: bool = False
    window_size: tuple[int, int] | None = None
    viewport: tuple[int, int] | None = None
    user_data_dir: str = ""
    profile_directory: str = ""
    storage_state: str = ""
    downloads_path: str = ""
    proxy: str = ""
    permissions: list[str] = Field(default_factory=list)
    channel: str = ""
    args: list[str] = Field(default_factory=list)
    keep_alive: bool = True


class BrowserAgentSettings(BaseModel):
    model_config = ConfigDict(extra="allow")

    domain_policy: BrowserDomainPolicy = Field(default_factory=BrowserDomainPolicy)
    max_actions_per_step: int = Field(default=4, ge=1)
    max_failures: int = Field(default=3, ge=1)
    final_response_after_failure: bool = True
    max_history_items: int = Field(default=50, ge=1)
    llm_timeout_seconds: int = Field(default=60, ge=1)
    step_timeout_seconds: int = Field(default=45, ge=1)
    directly_open_url: bool = True
    use_vision: VisionMode = "auto"
    vision_detail_level: Literal["low", "medium", "high"] = "medium"
    flash_mode: bool = False
    page_extraction_model_role: str = "fast"
    planner_model_role: str = "reasoning"
    fallback_model_role: str = ""
    redact_sensitive_data: bool = True

    def should_send_screenshot(self, *, structured_state_confidence: float) -> bool:
        if self.use_vision == "true":
            return True
        if self.use_vision == "false":
            return False
        return float(structured_state_confidence or 0.0) < 0.75


class BrowserToolDescriptor(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str
    description: str = ""
    action_schema: dict[str, object] = Field(default_factory=dict)
    allowed_domains: list[str] = Field(default_factory=list)
    risk_class: str = "read"
    has_sensitive_data: bool = False

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        normalized = str(value or "").strip()
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", normalized):
            raise ValueError("browser tool name must be alphanumeric plus dot, dash, or underscore")
        return normalized
