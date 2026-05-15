"""Browser session automation adapter — G5 split from ``software_tools``."""

from __future__ import annotations

import hashlib
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable

from ecosystem.config import get_settings

from .browser_agent.execution import PlaywrightExecutionAdapter, choose_execution_lane, playwright_available
from .browser_agent.observe_enrichment import page_state_from_observe_evidence
from .browser_agent.planning.recovery_ladder import plan_recovery
from .browser_agent.planning.verifier import VerificationSpec, verify_postconditions
from .browser_agent.schemas.failure_schema import BrowserFailureReport
from .browser_agent.structured_gate import analyze_structured_locator_ranking
from .browser_debug import BrowserDebugBridge
from .browser_extension import BrowserExtensionBridge
from .browser_tool_adapter import BrowserToolAdapter
from .gui_tool_adapter import GuiToolAdapter
from .software_tool_constants import (
    BROWSER_SESSION_ACTIONS,
    FORM_BLOCKED_FIELD_TYPES,
    FORM_CHECKBOX_FIELD_TYPES,
    FORM_SELECT_FIELD_TYPES,
    FORM_TEXT_FIELD_TYPES,
    WINDOWED_BROWSER_EXECUTABLES,
)
from .software_tool_helpers import (
    _browser_failure_report_category,
    _browser_failure_stage,
    _with_desktop_safety_event,
    _with_recovery_plan,
)
from .software_tool_models import ToolActionRequest, ToolAdapterRuntime
from .vision_inspector import ScreenshotVisionInspector

class BrowserSessionToolAdapter(ToolAdapterRuntime):
    def __init__(
        self,
        *,
        outputs_dir: Path,
        state_dir: Path | None = None,
        browser_adapter: BrowserToolAdapter | None = None,
        gui_adapter: "GuiToolAdapter | None" = None,
        inspector: ScreenshotVisionInspector | None = None,
        extension_bridge: BrowserExtensionBridge | None = None,
        debug_bridge: BrowserDebugBridge | None = None,
        playwright_adapter: PlaywrightExecutionAdapter | None = None,
    ) -> None:
        self.outputs_dir = outputs_dir
        self.state_dir = state_dir or get_settings().state_dir
        self.extension_bridge = extension_bridge or BrowserExtensionBridge(
            state_dir=self.state_dir,
            root_dir=get_settings().root_dir,
        )
        self.debug_bridge = debug_bridge or BrowserDebugBridge(
            state_dir=self.state_dir,
            root_dir=get_settings().root_dir,
        )
        self.browser_adapter = browser_adapter or BrowserToolAdapter(
            extension_bridge=self.extension_bridge,
            debug_bridge=self.debug_bridge,
        )
        self.gui_adapter = gui_adapter or GuiToolAdapter(outputs_dir=outputs_dir, state_dir=self.state_dir)
        self.inspector = inspector or ScreenshotVisionInspector()
        self.playwright_adapter = playwright_adapter or PlaywrightExecutionAdapter()

    def preview(self, request: ToolActionRequest) -> dict[str, Any]:
        action = str(request.action or "").strip().lower()
        if action not in BROWSER_SESSION_ACTIONS:
            raise ValueError(f"Unsupported browser_session action: {action}")
        parameters = dict(request.parameters or {})
        preview: dict[str, Any] = {
            "adapter_name": "browser_session",
            "action": action,
            "target": request.target,
            "parameters": parameters,
        }
        if action == "observe_page":
            target = str(request.target or "").strip()
            if target:
                normalized = self.browser_adapter._normalize_target(target)
                preview["target"] = normalized["normalized_target"]
                preview["target_kind"] = normalized["target_kind"]
            else:
                preview["target"] = ""
                preview["target_kind"] = "current_browser_page"
            preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("title") or "").strip()
            preview["goal"] = str(parameters.get("goal") or "").strip()
            return preview
        if action == "type_text":
            window_title = str(request.target or parameters.get("window_title") or "").strip()
            text = str(parameters.get("text") or parameters.get("keys") or "").strip()
            if not window_title:
                raise ValueError("browser_session type_text requires a window title target")
            if not text:
                raise ValueError("browser_session type_text requires text")
            preview["window_title"] = window_title
            preview["text"] = text
            preview["submit"] = bool(parameters.get("submit"))
            if (not request.policy_approved and not request.confirmed) or (
                request.confirmed and bool(request.confirmation_token)
            ):
                selected_window = self._pick_browser_window(self._browser_windows(timeout_seconds=5), hint=window_title)
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
            return preview
        if action == "fill_form":
            fields = self._normalize_form_fields(parameters.get("fields") or parameters.get("form_fields") or [])
            safety_block = self._registration_plan_safety_block(fields, parameters)
            if safety_block is not None:
                raise ValueError(str(safety_block.get("detail") or "browser_session fill_form blocked by registration safety policy"))
            missing_required = [
                field["label"]
                for field in fields
                if bool(field.get("required"))
                and field["type"] not in FORM_CHECKBOX_FIELD_TYPES
                and not str(field.get("value") or "").strip()
            ]
            if missing_required:
                raise ValueError(f"browser_session fill_form missing required field(s): {', '.join(missing_required)}")
            duplicate_labels = self._ambiguous_form_labels(fields)
            if duplicate_labels:
                raise ValueError(f"browser_session fill_form has ambiguous duplicate field label(s): {', '.join(duplicate_labels)}")
            navigation_target = str(parameters.get("navigation_target") or "").strip()
            if navigation_target:
                normalized = self.browser_adapter._normalize_target(navigation_target)
                preview["navigation_target"] = normalized["normalized_target"]
            sanitized_fields = [self._sanitize_form_field_for_evidence(field) for field in fields]
            sanitized_parameters = dict(parameters)
            sanitized_parameters["fields"] = sanitized_fields
            sanitized_parameters.pop("form_fields", None)
            preview["parameters"] = sanitized_parameters
            preview["fields"] = sanitized_fields
            preview["field_count"] = len(fields)
            preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("window_title") or "").strip()
            preview["submit_label"] = str(parameters.get("submit_label") or "").strip()
            preview["stop_before_submit"] = bool(parameters.get("stop_before_submit", True))
            preview["submission_pending"] = bool(preview["submit_label"] and preview["stop_before_submit"])
            preview["goal"] = str(parameters.get("goal") or "Fill the registration form fields and stop before submitting.").strip()
            if (not request.policy_approved and not request.confirmed) or (
                request.confirmed and bool(request.confirmation_token)
            ):
                selected_window = self._pick_browser_window(
                    self._browser_windows(timeout_seconds=5),
                    hint=str(preview.get("window_title_hint") or ""),
                )
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
            return preview
        if action == "follow_link":
            label = str(request.target or parameters.get("label") or parameters.get("text") or "").strip()
            url = str(parameters.get("url") or parameters.get("href") or "").strip()
            navigation_target = str(parameters.get("navigation_target") or "").strip()
            if navigation_target:
                normalized = self.browser_adapter._normalize_target(navigation_target)
                preview["navigation_target"] = normalized["normalized_target"]
            if not label and not url:
                raise ValueError("browser_session follow_link requires a visible link label or url")
            preview["label"] = label
            preview["url"] = url
            preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("window_title") or "").strip()
            semantic_target = self._semantic_target_hints(parameters)
            semantic_target.setdefault("target_role", "link")
            if label and "name" not in semantic_target:
                semantic_target["name"] = label
            preview["semantic_target"] = semantic_target
            preview["goal"] = str(
                parameters.get("goal")
                or (
                    f"Follow the link `{label}` and observe the destination page."
                    if label
                    else f"Open link destination `{url}` and observe the destination page."
                )
            ).strip()
            if (not request.policy_approved and not request.confirmed) or (
                request.confirmed and bool(request.confirmation_token)
            ):
                selected_window = self._pick_browser_window(
                    self._browser_windows(timeout_seconds=5),
                    hint=str(preview.get("window_title_hint") or ""),
                )
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
            return preview
        if action == "fill_field":
            label = str(request.target or parameters.get("label") or "").strip()
            value = str(parameters.get("value") or parameters.get("text") or "").strip()
            if not label:
                raise ValueError("browser_session fill_field requires a visible field label target")
            if not value:
                raise ValueError("browser_session fill_field requires a value")
            navigation_target = str(parameters.get("navigation_target") or "").strip()
            if navigation_target:
                normalized = self.browser_adapter._normalize_target(navigation_target)
                preview["navigation_target"] = normalized["normalized_target"]
            preview["label"] = label
            preview["value"] = value
            preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("window_title") or "").strip()
            preview["clear_first"] = bool(parameters.get("clear_first", True))
            preview["submit"] = bool(parameters.get("submit"))
            preview["semantic_target"] = self._semantic_target_hints(parameters)
            preview["goal"] = str(
                parameters.get("goal")
                or f"Locate the visible input field or form control associated with `{label}`."
            ).strip()
            if (not request.policy_approved and not request.confirmed) or (
                request.confirmed and bool(request.confirmation_token)
            ):
                selected_window = self._pick_browser_window(
                    self._browser_windows(timeout_seconds=5),
                    hint=str(preview.get("window_title_hint") or ""),
                )
                if selected_window is not None:
                    preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                    preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
            return preview
        label = str(request.target or parameters.get("label") or "").strip()
        if not label:
            raise ValueError("browser_session click_text requires a visible label target")
        navigation_target = str(parameters.get("navigation_target") or "").strip()
        if navigation_target:
            normalized = self.browser_adapter._normalize_target(navigation_target)
            preview["navigation_target"] = normalized["normalized_target"]
        preview["label"] = label
        preview["window_title_hint"] = str(parameters.get("window_title_hint") or parameters.get("window_title") or "").strip()
        preview["semantic_target"] = self._semantic_target_hints(parameters)
        preview["goal"] = str(parameters.get("goal") or f"Locate the visible control or text `{label}` and return its approximate click point.").strip()
        if (not request.policy_approved and not request.confirmed) or (
            request.confirmed and bool(request.confirmation_token)
        ):
            selected_window = self._pick_browser_window(
                self._browser_windows(timeout_seconds=5),
                hint=str(preview.get("window_title_hint") or ""),
            )
            if selected_window is not None:
                preview["expected_process_id"] = int(selected_window.get("process_id") or selected_window.get("id") or 0)
                preview["expected_window_handle"] = str(selected_window.get("window_handle") or "").strip()
        return preview

    @staticmethod
    def _semantic_target_hints(parameters: dict[str, Any]) -> dict[str, Any]:
        hints: dict[str, Any] = {}
        nested = parameters.get("semantic_target")
        if isinstance(nested, dict):
            for raw_key, raw_val in nested.items():
                if raw_val is None:
                    continue
                text = str(raw_val).strip()
                if text:
                    hints[str(raw_key)] = text
        for key in (
            "target_role",
            "role",
            "name",
            "nearby_text",
            "ordinal",
            "disambiguation",
            "expected_text",
            "testid",
            "data_testid",
            "id",
        ):
            value = parameters.get(key)
            if value is not None and str(value).strip():
                hints[key] = str(value).strip()
        return hints

    def execute(self, request: ToolActionRequest) -> dict[str, Any]:
        preview = getattr(request, "_preview", None)
        if not isinstance(preview, dict):
            preview = self.preview(request)
        action = str(preview["action"])
        timeout_seconds = max(1, int(request.timeout_seconds or 45))
        if action == "observe_page":
            return self._normalize_browser_session_failure(
                self._observe_page(preview, timeout_seconds=timeout_seconds),
                action=action,
                label=str(preview.get("target") or preview.get("label") or ""),
            )
        if action == "type_text":
            return self._normalize_browser_session_failure(
                self._type_text(preview, timeout_seconds=timeout_seconds),
                action=action,
                label=str(preview.get("window_title") or preview.get("target") or ""),
            )
        if action == "click_text":
            return self._normalize_browser_session_failure(
                self._click_text(preview, timeout_seconds=timeout_seconds),
                action=action,
                label=str(preview.get("label") or ""),
            )
        if action == "fill_field":
            return self._normalize_browser_session_failure(
                self._fill_field(preview, timeout_seconds=timeout_seconds),
                action=action,
                label=str(preview.get("label") or ""),
            )
        if action == "fill_form":
            return self._normalize_browser_session_failure(
                self._fill_form(preview, parameters=dict(request.parameters or {}), timeout_seconds=timeout_seconds),
                action=action,
                label=str(preview.get("goal") or "fill_form"),
            )
        if action == "follow_link":
            return self._normalize_browser_session_failure(
                self._follow_link(preview, timeout_seconds=timeout_seconds),
                action=action,
                label=str(preview.get("label") or preview.get("url") or "follow_link"),
            )
        raise ValueError(f"Unsupported browser_session action: {action}")

    def _normalize_form_fields(self, fields: Any) -> list[dict[str, Any]]:
        if not isinstance(fields, list) or not fields:
            raise ValueError("browser_session fill_form requires a non-empty fields list")
        normalized: list[dict[str, Any]] = []
        for index, raw_field in enumerate(fields, start=1):
            if not isinstance(raw_field, dict):
                raise ValueError(f"browser_session fill_form field #{index} must be an object")
            label = str(raw_field.get("label") or raw_field.get("name") or "").strip()
            if not label:
                raise ValueError(f"browser_session fill_form field #{index} requires a label")
            field_type = self._normalize_form_field_type(raw_field)
            if field_type not in FORM_TEXT_FIELD_TYPES | FORM_SELECT_FIELD_TYPES | FORM_CHECKBOX_FIELD_TYPES | FORM_BLOCKED_FIELD_TYPES:
                raise ValueError(f"browser_session fill_form field `{label}` has unsupported type `{field_type}`")
            normalized.append(
                {
                    "label": label,
                    "value": str(raw_field.get("value") or raw_field.get("text") or ""),
                    "type": field_type,
                    "required": bool(raw_field.get("required", False)),
                    "checked": self._truthy(raw_field.get("checked", raw_field.get("value", False))),
                    "purpose": str(raw_field.get("purpose") or "").strip().lower(),
                    "options": [str(item).strip() for item in (raw_field.get("options") or []) if str(item).strip()],
                    "nearby_text": str(raw_field.get("nearby_text") or "").strip(),
                    "ordinal": str(raw_field.get("ordinal") or "").strip(),
                    "disambiguation": str(raw_field.get("disambiguation") or "").strip(),
                    "target_role": str(raw_field.get("target_role") or raw_field.get("role") or "").strip(),
                    "name": str(raw_field.get("field_name") or raw_field.get("name") or "").strip(),
                    "testid": str(raw_field.get("testid") or "").strip(),
                    "data_testid": str(raw_field.get("data_testid") or "").strip(),
                    "id": str(raw_field.get("id") or "").strip(),
                }
            )
        return normalized

    def _normalize_form_field_type(self, raw_field: dict[str, Any]) -> str:
        raw_type = str(raw_field.get("type") or "").strip().lower()
        label = str(raw_field.get("label") or raw_field.get("name") or "").strip().lower()
        placeholder = str(raw_field.get("placeholder") or "").strip().lower()
        name = str(raw_field.get("name") or "").strip().lower()
        combined = " ".join(part for part in (raw_type, label, placeholder, name) if part)
        if raw_type:
            if raw_type == "telephone":
                return "phone"
            if raw_type == "country":
                return "select"
            if raw_type in {"terms", "terms_checkbox"}:
                return "terms_checkbox"
            if raw_type in {"marketing", "newsletter", "marketing_checkbox"}:
                return "marketing_checkbox"
            if raw_type in {"select-one", "combobox"}:
                return "select"
        if any(marker in combined for marker in ("captcha", "recaptcha", "hcaptcha")):
            return "captcha"
        if any(marker in combined for marker in ("otp", "one time", "verification code", "ma xac minh", "mã xác minh")):
            return "otp"
        if any(marker in combined for marker in ("credit card", "payment", "card number", "thanh toan", "thanh toán")):
            return "payment"
        if "password" in combined or "mat khau" in combined or "mật khẩu" in combined:
            return "password"
        if "email" in combined:
            return "email"
        if any(marker in combined for marker in ("phone", "mobile", "tel", "dien thoai", "điện thoại")):
            return "phone"
        if any(marker in combined for marker in ("country", "select", "dropdown", "quoc gia", "quốc gia")):
            return "select"
        if any(marker in combined for marker in ("terms", "privacy", "agree", "đồng ý", "dong y")):
            return "terms_checkbox"
        if any(marker in combined for marker in ("marketing", "newsletter", "promotion")):
            return "marketing_checkbox"
        return raw_type or "text"

    def _registration_plan_safety_block(
        self,
        fields: list[dict[str, Any]],
        parameters: dict[str, Any],
    ) -> dict[str, Any] | None:
        page_text = self._normalize_policy_text(
            " ".join(
                [
                    str(parameters.get("visible_text") or ""),
                    str(parameters.get("page_text") or ""),
                    str(parameters.get("page_state") or ""),
                ]
            )
        )
        if any(marker in page_text for marker in ("captcha", "recaptcha", "hcaptcha")):
            return {"detail": "browser_session fill_form blocked because CAPTCHA is present."}
        if any(marker in page_text for marker in ("payment", "credit card", "card number", "thanh toan", "thanh toán")):
            return {"detail": "browser_session fill_form blocked because payment information is present."}
        for field in fields:
            field_type = str(field.get("type") or "").strip().lower()
            label = str(field.get("label") or "").strip()
            if field_type in FORM_BLOCKED_FIELD_TYPES:
                return {"detail": f"browser_session fill_form blocked unsafe field `{label}` of type `{field_type}`."}
            if field_type == "terms_checkbox" and self._should_check_checkbox(field):
                if not bool(parameters.get("terms_accepted") or parameters.get("agree_terms") or parameters.get("user_accepted_terms")):
                    return {"detail": f"browser_session fill_form requires explicit user approval before checking terms field `{label}`."}
        return None

    def _normalize_policy_text(self, text: str) -> str:
        lowered = str(text or "").lower().strip()
        return re.sub(r"\s+", " ", lowered)

    def _truthy(self, value: Any) -> bool:
        if isinstance(value, bool):
            return value
        return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on", "checked", "agree", "accepted"}

    def _should_check_checkbox(self, field: dict[str, Any]) -> bool:
        if "checked" in field:
            return bool(field.get("checked"))
        return self._truthy(field.get("value"))

    def _ambiguous_form_labels(self, fields: list[dict[str, Any]]) -> list[str]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for field in fields:
            grouped.setdefault(str(field.get("label") or "").strip().lower(), []).append(field)
        ambiguous: list[str] = []
        for label, items in grouped.items():
            if len(items) < 2:
                continue
            if any(
                not (
                    str(item.get("nearby_text") or "").strip()
                    or str(item.get("ordinal") or "").strip()
                    or str(item.get("disambiguation") or "").strip()
                )
                for item in items
            ):
                ambiguous.append(label)
        return ambiguous

    def _sanitize_form_field_for_evidence(self, field: dict[str, Any]) -> dict[str, Any]:
        field_type = str(field.get("type") or "").strip().lower()
        value = str(field.get("value") or "")
        return {
            "label": str(field.get("label") or "").strip(),
            "type": field_type,
            "required": bool(field.get("required")),
            "value": "[redacted]" if field_type == "password" and value else value,
            "value_length": len(value),
            "checked": bool(field.get("checked")),
            "purpose": str(field.get("purpose") or "").strip(),
            "options": list(field.get("options") or []),
            "nearby_text": str(field.get("nearby_text") or "").strip(),
            "ordinal": str(field.get("ordinal") or "").strip(),
            "disambiguation": str(field.get("disambiguation") or "").strip(),
        }

    def _sanitize_field_evidence(self, evidence: dict[str, Any], field: dict[str, Any]) -> dict[str, Any]:
        sanitized = dict(evidence or {})
        if str(field.get("type") or "").strip().lower() == "password":
            if "value" in sanitized:
                sanitized["value"] = "[redacted]"
            if "keys" in sanitized:
                sanitized["keys"] = "[redacted]"
        return sanitized

    def _finalize_observe_page_result(self, result: dict[str, Any]) -> dict[str, Any]:
        if str(result.get("status") or "") != "completed":
            return result
        evidence = dict(result.get("evidence") or {})
        payload = page_state_from_observe_evidence(evidence)
        if not payload:
            return result
        return {**result, "evidence": {**evidence, "page_state": payload}}

    def _normalize_browser_session_failure(
        self,
        result: dict[str, Any],
        *,
        action: str,
        label: str,
    ) -> dict[str, Any]:
        status = str(result.get("status") or "").strip()
        if status not in {"blocked", "failed"}:
            return result
        failure_category = str(result.get("failure_category") or "verification_failed").strip() or "verification_failed"
        evidence = dict(result.get("evidence") or {})
        detail = str(result.get("detail") or f"Browser session {action} failed.").strip()
        if "recovery" not in evidence:
            evidence = _with_recovery_plan(evidence, failure_detail=detail)
        if "recovery_attempts" not in evidence:
            evidence["recovery_attempts"] = [dict(evidence.get("recovery") or {})]
        stage = _browser_failure_stage(evidence=evidence, failure_category=failure_category)
        report_category = _browser_failure_report_category(
            evidence=evidence,
            failure_category=failure_category,
            detail=detail,
        )
        browser_agent = dict(evidence.get("browser_agent") or {})
        if not isinstance(browser_agent.get("failure_report"), dict):
            browser_agent["failure_report"] = BrowserFailureReport(
                failure_category=report_category,  # type: ignore[arg-type]
                stage=stage,  # type: ignore[arg-type]
                detail=detail or str(label or action),
                recovery_attempts=list(evidence.get("recovery_attempts") or []),
                safe_to_retry=report_category not in {"popup_interrupted", "download_not_started"},
            ).model_dump()
        evidence["browser_agent"] = browser_agent
        return {
            **result,
            "evidence": evidence,
            "failure_category": failure_category,
        }

    def _structured_locator_pre_block(
        self,
        *,
        label: str,
        semantic_target: dict[str, Any],
        navigation: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        analysis = analyze_structured_locator_ranking(label=label, semantic_target=semantic_target)
        if analysis.get("status") != "ambiguous":
            return None
        alternatives = list(analysis.get("alternatives") or [])
        detail = (
            f"Refused to act on `{label}` because structured locator hints "
            "produced multiple equally ranked targets."
        )
        return {
            "status": "blocked",
            "detail": detail,
            "evidence": _with_recovery_plan(
                _with_desktop_safety_event(
                    {
                        "label": label,
                        "navigation": (navigation or {}).get("evidence") or {},
                        "screenshot_path": "",
                        "confidence": 0.0,
                        "reason": "structured_locator_ambiguous",
                        "alternatives": alternatives,
                        "semantic_target": dict(semantic_target or {}),
                        "locate_attempts": 0,
                        "browser_agent": {"resolver": analysis},
                    },
                    safety_event="ambiguous_target",
                ),
                failure_detail=detail,
            ),
            "failure_category": "verification_failed",
        }

    def _structured_locator_execution_plan(
        self,
        *,
        label: str,
        semantic_target: dict[str, Any],
    ) -> dict[str, Any] | None:
        analysis = analyze_structured_locator_ranking(label=label, semantic_target=semantic_target)
        if analysis.get("status") != "ok":
            return None
        selector = str(analysis.get("selector") or "").strip()
        if not selector:
            return None
        lane = choose_execution_lane(
            structured_path_available=True,
            playwright_installed=playwright_available(),
        )
        return {
            "selector": selector,
            "lane": lane,
            "resolver": analysis,
        }

    def _try_structured_click(
        self,
        *,
        label: str,
        semantic_target: dict[str, Any],
    ) -> dict[str, Any] | None:
        plan = self._structured_locator_execution_plan(label=label, semantic_target=semantic_target)
        if plan is None or str(plan.get("lane") or "") != "playwright":
            return None
        result = self.playwright_adapter.click_locator(str(plan["selector"]))
        evidence = {
            **dict(result.get("evidence") or {}),
            "label": label,
            "semantic_target": dict(semantic_target or {}),
            "browser_agent": {"resolver": plan["resolver"]},
            "selector": str(plan["selector"]),
            "model": "playwright",
            "via": "playwright",
            "execution_lane": "playwright",
        }
        out = {**result, "evidence": evidence}
        return self._finalize_post_action_verification(out, label=label)

    def _try_structured_fill(
        self,
        *,
        label: str,
        value: str,
        clear_first: bool,
        submit: bool,
        semantic_target: dict[str, Any],
    ) -> dict[str, Any] | None:
        plan = self._structured_locator_execution_plan(label=label, semantic_target=semantic_target)
        if plan is None or str(plan.get("lane") or "") != "playwright":
            return None
        result = self.playwright_adapter.fill_locator(str(plan["selector"]), value)
        evidence = {
            **dict(result.get("evidence") or {}),
            "label": label,
            "value": value,
            "submitted": submit,
            "cleared_first": clear_first,
            "semantic_target": dict(semantic_target or {}),
            "browser_agent": {"resolver": plan["resolver"]},
            "selector": str(plan["selector"]),
            "model": "playwright",
            "via": "playwright",
            "execution_lane": "playwright",
        }
        return {**result, "evidence": evidence}

    def _observe_page(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        target = str(preview["target"] or "").strip()
        goal = str(preview.get("goal") or "").strip() or "Describe the visible browser page."
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        if not target:
            debug_snapshot = self.debug_bridge.snapshot()
            last_page_url = str(debug_snapshot.get("last_page_url") or "").strip()
            last_page_title = str(debug_snapshot.get("last_page_title") or "").strip()
            if last_page_url:
                target = last_page_url
            if not window_title_hint and last_page_title:
                window_title_hint = last_page_title
        extension_result = self.extension_bridge.observe_page(
            target_url=target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if extension_result is not None:
            return self._finalize_observe_page_result(extension_result)
        cdp_result = self.debug_bridge.observe_page(
            target_url=target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if cdp_result is not None:
            return self._finalize_observe_page_result(cdp_result)
        if not target:
            return {
                "status": "failed",
                "detail": "No current browser session was available to observe.",
                "evidence": {"target": "", "target_kind": "current_browser_page"},
                "failure_category": "desktop_session_unavailable",
            }
        navigation = self.browser_adapter.execute(
            ToolActionRequest(
                adapter_name="web_browser",
                action="open_url",
                target=target,
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        time.sleep(2.0)
        windows = self._browser_windows(timeout_seconds=timeout_seconds)
        selected_window = self._pick_browser_window(windows, hint=window_title_hint or self._default_window_hint(target))
        desktop_session_attached = bool(windows)
        if selected_window is not None:
            self._activate_window(selected_window.get("window_title") or "", timeout_seconds=timeout_seconds)
            time.sleep(0.5)
        capture = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="capture_screen",
                parameters={"max_width": 1440, "max_height": 900},
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "status": str(capture.get("status") or "failed"),
                "detail": str(capture.get("detail") or "Browser session capture failed."),
                "evidence": {
                    "target": target,
                    "navigation": (navigation.get("evidence") or {}),
                },
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = str((((capture.get("evidence") or {}).get("screenshot_path")) or "")).strip()
        inspection = self.inspector.describe_screen(
            image_path=Path(screenshot_path),
            goal=goal,
            context=(
                f"Expected target: {target}. "
                f"Window hint: {window_title_hint or self._default_window_hint(target) or 'n/a'}."
            ),
        )
        if not bool(inspection.get("supported")):
            ocr_result = self._ocr_screenshot(Path(screenshot_path), timeout_seconds=timeout_seconds)
            ocr_text = str(ocr_result.get("text") or "").strip()
            if not ocr_text:
                detail = str(
                    inspection.get("detail")
                    or ocr_result.get("detail")
                    or "Vision inspection and OCR are not available."
                )
                if not desktop_session_attached:
                    detail = (
                        "No visible browser window could be enumerated for this process. "
                        "The GUI runtime is likely not attached to the active desktop session."
                    )
                return {
                    "status": "blocked",
                    "detail": detail,
                    "evidence": _with_desktop_safety_event(
                        {
                            "target": target,
                            "screenshot_path": screenshot_path,
                            "navigation": (navigation.get("evidence") or {}),
                            "window_count": len(windows),
                            "window_title": str((selected_window or {}).get("window_title") or ""),
                            "desktop_session_attached": desktop_session_attached,
                        },
                        safety_event=(
                            "desktop_session_detached" if not desktop_session_attached else "target_not_visible"
                        ),
                    ),
                    "failure_category": "verification_failed",
                }
            inspection = {
                "summary": "",
                "visible_text": ocr_text,
                "key_points": [],
                "page_hint": str((selected_window or {}).get("window_title") or self._default_window_hint(target)),
                "visible": True,
                "confidence": float(ocr_result.get("confidence") or 0.6),
                "model": str(ocr_result.get("engine") or "windows_ocr"),
            }
        return self._finalize_observe_page_result(
            {
                "status": "completed",
                "detail": "Browser session observation completed.",
                "evidence": {
                    "target": target,
                    "navigation": (navigation.get("evidence") or {}),
                    "window_count": len(windows),
                    "window_title": str((selected_window or {}).get("window_title") or ""),
                    "desktop_session_attached": desktop_session_attached,
                    "screenshot_path": screenshot_path,
                    "summary": str(inspection.get("summary") or ""),
                    "visible_text": str(inspection.get("visible_text") or ""),
                    "key_points": list(inspection.get("key_points") or []),
                    "page_hint": str(inspection.get("page_hint") or ""),
                    "visible": bool(inspection.get("visible")),
                    "confidence": float(inspection.get("confidence") or 0.0),
                    "model": str(inspection.get("model") or ""),
                },
            }
        )

    def _follow_link(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        label = str(preview.get("label") or "").strip()
        url = str(preview.get("url") or "").strip()
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        navigation_target = str(preview.get("navigation_target") or "").strip()
        semantic_target = dict(preview.get("semantic_target") or {})
        goal = str(preview.get("goal") or "").strip() or "Follow the requested link and observe the destination page."
        follow_result: dict[str, Any]
        observe_target = ""
        observe_window_title_hint = window_title_hint
        if url:
            open_result = self.browser_adapter.execute(
                ToolActionRequest(
                    adapter_name="web_browser",
                    action="open_url",
                    target=url,
                    policy_approved=True,
                    timeout_seconds=timeout_seconds,
                )
            )
            follow_result = {
                "status": str(open_result.get("status") or "failed"),
                "detail": str(open_result.get("detail") or "Browser open request failed."),
                "evidence": {
                    **dict(open_result.get("evidence") or {}),
                    "url": url,
                    "follow_mode": "direct_url",
                    "label": label,
                },
                "failure_category": open_result.get("failure_category"),
            }
            observe_target = url
        else:
            click_preview = {
                **preview,
                "action": "click_text",
                "label": label,
                "semantic_target": semantic_target or {"target_role": "link", "name": label},
                "goal": f"Follow the visible link `{label}`.",
            }
            follow_result = self._click_text(click_preview, timeout_seconds=timeout_seconds)
            observe_target = str((follow_result.get("evidence") or {}).get("observed_url") or "").strip()
        if str(follow_result.get("status") or "").strip() != "completed":
            return follow_result
        observe_preview = {
            "action": "observe_page",
            "target": observe_target,
            "window_title_hint": observe_window_title_hint,
            "goal": goal,
            "navigation_target": navigation_target,
            "parameters": {},
        }
        observe_result = self._observe_page(observe_preview, timeout_seconds=timeout_seconds)
        evidence = dict(observe_result.get("evidence") or {})
        evidence["follow_action"] = {
            "mode": "direct_url" if url else "click_text",
            "label": label,
            "url": url,
            "navigation_target": navigation_target,
            "semantic_target": semantic_target,
            "result": dict(follow_result.get("evidence") or {}),
        }
        return {
            **observe_result,
            "detail": str(observe_result.get("detail") or follow_result.get("detail") or "Follow link completed."),
            "evidence": evidence,
            "failure_category": observe_result.get("failure_category"),
        }

    def _type_text(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        window_title = str(preview["window_title"] or "").strip()
        text = str(preview["text"] or "").strip()
        submit = bool(preview.get("submit"))
        keys = f"{text}{{ENTER}}" if submit else text
        result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="send_keys",
                target=window_title,
                parameters={
                    "keys": keys,
                    "pause_ms": 350,
                    "allow_active_window_fallback": False,
                    "require_target_match": True,
                    "expected_process_id": int(preview.get("expected_process_id") or 0),
                    "expected_window_handle": str(preview.get("expected_window_handle") or "").strip(),
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        return {
            "status": str(result.get("status") or "failed"),
            "detail": str(result.get("detail") or "Browser session typing failed."),
            "evidence": {
                **dict(result.get("evidence") or {}),
                "submitted": submit,
            },
            "failure_category": result.get("failure_category"),
        }

    def _click_text(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        label = str(preview["label"] or "").strip()
        navigation_target = str(preview.get("navigation_target") or "").strip()
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        semantic_target = dict(preview.get("semantic_target") or {})
        extension_result = self.extension_bridge.click_text(
            label=label,
            target_url=navigation_target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if extension_result is not None:
            return self._finalize_post_action_verification(extension_result, label=label)
        cdp_result = self.debug_bridge.click_text(
            label=label,
            target_url=navigation_target,
            title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        if cdp_result is not None:
            return self._finalize_post_action_verification(cdp_result, label=label)
        structured_block = self._structured_locator_pre_block(
            label=label,
            semantic_target=semantic_target,
            navigation=None,
        )
        if structured_block is not None:
            return structured_block
        structured_click = self._try_structured_click(label=label, semantic_target=semantic_target)
        if structured_click is not None:
            return structured_click
        locate_state = self._locate_browser_target(
            target_label=label,
            navigation_target=navigation_target,
            window_title_hint=window_title_hint,
            locate_context=self._target_locate_context(
                base_context="Browser window hint: {window_hint}.",
                semantic_target=semantic_target,
            ),
            timeout_seconds=timeout_seconds,
        )
        navigation = locate_state["navigation"]
        selected_window = locate_state["selected_window"]
        capture = locate_state["capture"]
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "status": str(capture.get("status") or "failed"),
                "detail": str(capture.get("detail") or "Browser session capture failed."),
                "evidence": {"label": label, "navigation": (navigation or {}).get("evidence") or {}},
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = str(locate_state.get("screenshot_path") or "").strip()
        location = dict(locate_state.get("location") or {})
        locate_attempts = int(locate_state.get("locate_attempts") or 1)
        if not bool(location.get("supported")):
            detail = str(location.get("detail") or "Vision locate is not available.")
            return {
                "status": "blocked",
                "detail": detail,
                "evidence": _with_recovery_plan(
                    _with_desktop_safety_event(
                        {
                            "label": label,
                            "navigation": (navigation or {}).get("evidence") or {},
                            "screenshot_path": screenshot_path,
                            "locate_attempts": locate_attempts,
                        },
                        safety_event="target_not_visible",
                    ),
                    failure_detail=detail,
                ),
                "failure_category": "verification_failed",
            }
        if not bool(location.get("found")):
            detail = f"Could not locate a clickable target for `{label}`."
            return {
                "status": "blocked",
                "detail": detail,
                "evidence": _with_recovery_plan(
                    _with_desktop_safety_event(
                        {
                            "label": label,
                            "navigation": (navigation or {}).get("evidence") or {},
                            "screenshot_path": screenshot_path,
                            "confidence": float(location.get("confidence") or 0.0),
                            "reason": str(location.get("reason") or ""),
                            "locate_attempts": locate_attempts,
                        },
                        safety_event="target_not_visible",
                    ),
                    failure_detail=detail,
                ),
                "failure_category": "verification_failed",
            }
        ambiguity = self._ambiguous_target_block(
            label=label,
            navigation=navigation,
            screenshot_path=screenshot_path,
            location=location,
            locate_attempts=locate_attempts,
            semantic_target=semantic_target,
        )
        if ambiguity is not None:
            return ambiguity
        capture_evidence = dict(capture.get("evidence") or {})
        scale = float(capture_evidence.get("scale") or 1.0)
        click_x = int(location.get("x") or 0)
        click_y = int(location.get("y") or 0)
        if scale > 0 and scale < 1.0:
            click_x = int(round(click_x / scale))
            click_y = int(round(click_y / scale))
        expected_window_title = str((selected_window or {}).get("window_title") or window_title_hint).strip()
        expected_process_id = int((selected_window or {}).get("process_id") or (selected_window or {}).get("id") or 0)
        expected_window_handle = str((selected_window or {}).get("window_handle") or "").strip()
        click_result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="click_point",
                parameters={
                    "x": click_x,
                    "y": click_y,
                    "expected_window_title": expected_window_title,
                    "require_target_match": bool(expected_window_title),
                    "expected_process_id": expected_process_id,
                    "expected_window_handle": expected_window_handle,
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        post_action = self._observe_post_action(
            before_screenshot_path=Path(screenshot_path),
            goal=f"Describe the visible browser page after clicking `{label}`.",
            context=(
                f"Clicked label: {label}. "
                f"Browser window hint: {window_title_hint or str((selected_window or {}).get('window_title') or 'n/a')}."
            ),
            default_page_hint=str((selected_window or {}).get("window_title") or window_title_hint or self._default_window_hint(navigation_target)),
            timeout_seconds=timeout_seconds,
        )
        post_submit = self._classify_registration_post_submit(post_action, clicked_label=label)
        return self._finalize_post_action_verification(
            {
            "status": str(click_result.get("status") or "failed"),
            "detail": str(click_result.get("detail") or "Browser session click failed."),
            "evidence": {
                **dict(click_result.get("evidence") or {}),
                "label": label,
                "navigation": (navigation or {}).get("evidence") or {},
                "screenshot_path": screenshot_path,
                "capture_scale": scale,
                "confidence": float(location.get("confidence") or 0.0),
                "reason": str(location.get("reason") or ""),
                "matched_text": str(location.get("matched_text") or ""),
                "element_role": str(location.get("element_role") or ""),
                "alternatives": list(location.get("alternatives") or []),
                "semantic_target": dict(preview.get("semantic_target") or {}),
                "locate_attempts": locate_attempts,
                "window_title": str((selected_window or {}).get("window_title") or ""),
                "process_id": expected_process_id,
                "window_handle": expected_window_handle,
                "post_action": post_action,
                "post_submit": post_submit,
            },
            "failure_category": click_result.get("failure_category"),
            },
            label=label,
            recovery_observer=lambda: self._observe_post_action(
                before_screenshot_path=Path(screenshot_path),
                goal=f"Describe the visible browser page after clicking `{label}`.",
                context=(
                    f"Clicked label: {label}. "
                    f"Browser window hint: {window_title_hint or str((selected_window or {}).get('window_title') or 'n/a')}."
                ),
                default_page_hint=str((selected_window or {}).get("window_title") or window_title_hint or self._default_window_hint(navigation_target)),
                timeout_seconds=timeout_seconds,
            ),
        )

    def _post_action_verification_snapshot(
        self,
        *,
        post_action: dict[str, Any],
        label: str,
    ) -> tuple[bool, dict[str, Any], dict[str, Any], str]:
        post_submit = self._classify_registration_post_submit(post_action, clicked_label=label)
        verification_specs = [VerificationSpec("post_action_observed", True)]
        verified, verification_detail = verify_postconditions(
            verification_specs,
            {
                "post_action_observed": lambda: bool(post_action.get("observed")),
            },
        )
        verification = {
            "verified": bool(verified),
            "detail": str(verification_detail),
            "stage": "verify",
            "post_submit_status": str(post_submit.get("status") or "unknown"),
            "specs": [{"kind": spec.kind, "expected": spec.expected} for spec in verification_specs],
        }
        detail = f"Post-action verification failed for `{label}`: {verification_detail}."
        return bool(verified), post_submit, verification, detail

    def _finalize_post_action_verification(
        self,
        result: dict[str, Any],
        *,
        label: str,
        recovery_observer: Callable[[], dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        evidence = result.get("evidence")
        if not isinstance(evidence, dict):
            return result
        post_action = evidence.get("post_action")
        if not isinstance(post_action, dict):
            return result
        verified, post_submit, verification, detail = self._post_action_verification_snapshot(
            post_action=post_action,
            label=label,
        )
        evidence["post_submit"] = post_submit
        evidence["verification"] = verification
        if verified:
            return result
        recovery_attempts: list[dict[str, Any]] = []
        if recovery_observer is not None:
            recovery = plan_recovery(1, failure_detail=detail)
            attempt: dict[str, Any] = {
                "level": int(recovery.get("level") or 1),
                "action": str(recovery.get("action") or "requery_snapshot"),
                "detail": str(recovery.get("detail") or detail),
                "stage": "verify",
                "status": "running",
            }
            recovered_post_action = recovery_observer()
            attempt["status"] = "completed"
            attempt["post_action"] = dict(recovered_post_action or {})
            recovery_attempts.append(attempt)
            if isinstance(recovered_post_action, dict):
                evidence["post_action"] = recovered_post_action
                verified, post_submit, verification, detail = self._post_action_verification_snapshot(
                    post_action=recovered_post_action,
                    label=label,
                )
                evidence["post_submit"] = post_submit
                evidence["verification"] = {
                    **verification,
                    "recovered": True,
                }
                evidence["recovery_attempts"] = recovery_attempts
                if verified:
                    evidence["recovery"] = recovery
                    evidence["recovery_level"] = int(recovery.get("level") or 1)
                    return result
        evidence = _with_recovery_plan(evidence, failure_detail=detail)
        if recovery_attempts:
            evidence["recovery_attempts"] = recovery_attempts
        browser_agent = dict(evidence.get("browser_agent") or {})
        browser_agent["failure_report"] = BrowserFailureReport(
            failure_category="verification_failed",
            stage="verify",
            detail=detail,
            recovery_attempts=list(evidence.get("recovery_attempts") or [dict(evidence.get("recovery") or {})]),
            safe_to_retry=True,
        ).model_dump()
        evidence["browser_agent"] = browser_agent
        return {
            **result,
            "status": "blocked",
            "detail": detail,
            "evidence": evidence,
            "failure_category": "verification_failed",
        }

    def _classify_registration_post_submit(self, post_action: dict[str, Any], *, clicked_label: str = "") -> dict[str, Any]:
        text = self._normalize_policy_text(
            " ".join(
                [
                    str(clicked_label or ""),
                    str(post_action.get("summary") or ""),
                    str(post_action.get("visible_text") or ""),
                    str(post_action.get("detail") or ""),
                    " ".join(str(item) for item in (post_action.get("safety_cues") or [])),
                    " ".join(str(item) for item in (post_action.get("validation_errors") or [])),
                    str(post_action.get("modal_or_banner") or ""),
                ]
            )
        )
        status = "unknown"
        blocking_reason = ""
        if any(marker in text for marker in ("captcha", "recaptcha", "hcaptcha")):
            status = "human_required"
            blocking_reason = "captcha"
        elif any(marker in text for marker in ("otp", "one time", "verification code", "ma xac minh", "mã xác minh")):
            status = "human_required"
            blocking_reason = "otp"
        elif any(marker in text for marker in ("verify your email", "check your email", "xac nhan email", "xác nhận email")):
            status = "email_verification_required"
            blocking_reason = "email_verification"
        elif any(marker in text for marker in ("required", "invalid", "error", "try again", "validation", "khong hop le", "không hợp lệ", "bat buoc", "bắt buộc")):
            status = "validation_error"
            blocking_reason = "validation"
        elif any(marker in text for marker in ("success", "welcome", "account created", "created your account", "dang ky thanh cong", "đăng ký thành công")):
            status = "success"
        return {
            "status": status,
            "blocking_reason": blocking_reason,
            "observed": bool(post_action.get("observed")),
            "ui_changed": bool(post_action.get("ui_changed")),
            "vision_model": str(post_action.get("model") or ""),
            "validation_errors": [str(item) for item in (post_action.get("validation_errors") or []) if str(item).strip()],
            "safety_cues": [str(item) for item in (post_action.get("safety_cues") or []) if str(item).strip()],
        }

    def _fill_field(self, preview: dict[str, Any], *, timeout_seconds: int) -> dict[str, Any]:
        label = str(preview["label"] or "").strip()
        value = str(preview["value"] or "").strip()
        navigation_target = str(preview.get("navigation_target") or "").strip()
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        clear_first = bool(preview.get("clear_first", True))
        submit = bool(preview.get("submit"))
        semantic_target = dict(preview.get("semantic_target") or {})
        extension_result = self.extension_bridge.fill_field(
            label=label,
            value=value,
            target_url=navigation_target,
            title_hint=window_title_hint,
            submit=submit,
            timeout_seconds=timeout_seconds,
        )
        if extension_result is not None:
            return extension_result
        cdp_result = self.debug_bridge.fill_field(
            label=label,
            value=value,
            target_url=navigation_target,
            title_hint=window_title_hint,
            submit=submit,
            timeout_seconds=timeout_seconds,
        )
        if cdp_result is not None:
            return cdp_result
        structured_block = self._structured_locator_pre_block(
            label=label,
            semantic_target=semantic_target,
            navigation=None,
        )
        if structured_block is not None:
            return structured_block
        structured_fill = self._try_structured_fill(
            label=label,
            value=value,
            clear_first=clear_first,
            submit=submit,
            semantic_target=semantic_target,
        )
        if structured_fill is not None:
            return structured_fill
        locate_state = self._locate_browser_target(
            target_label=label,
            navigation_target=navigation_target,
            window_title_hint=window_title_hint,
            locate_context=self._target_locate_context(
                base_context=(
                f"Locate the visible field or control associated with `{label}`. "
                "Browser window hint: {window_hint}."
                ),
                semantic_target=semantic_target,
            ),
            timeout_seconds=timeout_seconds,
        )
        navigation = locate_state["navigation"]
        windows = list(locate_state.get("windows") or [])
        selected_window = locate_state["selected_window"]
        capture = locate_state["capture"]
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "status": str(capture.get("status") or "failed"),
                "detail": str(capture.get("detail") or "Browser session capture failed."),
                "evidence": {"label": label, "navigation": (navigation or {}).get("evidence") or {}},
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = str(locate_state.get("screenshot_path") or "").strip()
        location = dict(locate_state.get("location") or {})
        locate_attempts = int(locate_state.get("locate_attempts") or 1)
        if not bool(location.get("supported")):
            detail = str(location.get("detail") or "Vision locate is not available.")
            return {
                "status": "blocked",
                "detail": detail,
                "evidence": _with_recovery_plan(
                    _with_desktop_safety_event(
                        {
                            "label": label,
                            "navigation": (navigation or {}).get("evidence") or {},
                            "screenshot_path": screenshot_path,
                            "locate_attempts": locate_attempts,
                        },
                        safety_event="target_not_visible",
                    ),
                    failure_detail=detail,
                ),
                "failure_category": "verification_failed",
            }
        if not bool(location.get("found")):
            detail = f"Could not locate a fillable target for `{label}`."
            return {
                "status": "blocked",
                "detail": detail,
                "evidence": _with_recovery_plan(
                    _with_desktop_safety_event(
                        {
                            "label": label,
                            "navigation": (navigation or {}).get("evidence") or {},
                            "screenshot_path": screenshot_path,
                            "confidence": float(location.get("confidence") or 0.0),
                            "reason": str(location.get("reason") or ""),
                            "locate_attempts": locate_attempts,
                        },
                        safety_event="target_not_visible",
                    ),
                    failure_detail=detail,
                ),
                "failure_category": "verification_failed",
            }
        ambiguity = self._ambiguous_target_block(
            label=label,
            navigation=navigation,
            screenshot_path=screenshot_path,
            location=location,
            locate_attempts=locate_attempts,
            semantic_target=semantic_target,
        )
        if ambiguity is not None:
            return ambiguity
        capture_evidence = dict(capture.get("evidence") or {})
        click_x, click_y = self._screen_point_from_location(location, capture_evidence)
        expected_window_title = str((selected_window or {}).get("window_title") or window_title_hint).strip()
        expected_process_id = int((selected_window or {}).get("process_id") or (selected_window or {}).get("id") or 0)
        expected_window_handle = str((selected_window or {}).get("window_handle") or "").strip()
        click_result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="click_point",
                parameters={
                    "x": click_x,
                    "y": click_y,
                    "expected_window_title": expected_window_title,
                    "require_target_match": True,
                    "expected_process_id": expected_process_id,
                    "expected_window_handle": expected_window_handle,
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        if str(click_result.get("status") or "").strip() != "completed":
            return {
                "status": str(click_result.get("status") or "failed"),
                "detail": str(click_result.get("detail") or "Browser session click failed."),
                "evidence": {
                    **dict(click_result.get("evidence") or {}),
                    "label": label,
                    "navigation": (navigation or {}).get("evidence") or {},
                    "screenshot_path": screenshot_path,
                    "capture_scale": float(capture_evidence.get("scale") or 1.0),
                    "confidence": float(location.get("confidence") or 0.0),
                    "reason": str(location.get("reason") or ""),
                    "matched_text": str(location.get("matched_text") or ""),
                    "element_role": str(location.get("element_role") or ""),
                    "alternatives": list(location.get("alternatives") or []),
                    "semantic_target": dict(preview.get("semantic_target") or {}),
                    "locate_attempts": locate_attempts,
                    "window_title": str((selected_window or {}).get("window_title") or ""),
                },
                "failure_category": click_result.get("failure_category"),
            }
        keys = value
        if clear_first:
            keys = "^a{BACKSPACE}" + keys
        if submit:
            keys += "{ENTER}"
        window_title = str((selected_window or {}).get("window_title") or window_title_hint or self._default_window_hint(navigation_target)).strip()
        type_result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="send_keys",
                target=window_title,
                parameters={
                    "keys": keys,
                    "pause_ms": 350,
                    "allow_active_window_fallback": False,
                    "require_target_match": True,
                    "expected_process_id": expected_process_id,
                    "expected_window_handle": expected_window_handle,
                },
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        post_action = self._observe_post_action(
            before_screenshot_path=Path(screenshot_path),
            goal=f"Describe the visible browser page after filling `{label}`.",
            context=(
                f"Filled field: {label}. "
                f"Value length: {len(value)}. "
                f"Browser window hint: {window_title_hint or str((selected_window or {}).get('window_title') or 'n/a')}."
            ),
            default_page_hint=str((selected_window or {}).get("window_title") or window_title),
            timeout_seconds=timeout_seconds,
        )
        return self._finalize_post_action_verification(
            {
            "status": str(type_result.get("status") or "failed"),
            "detail": str(type_result.get("detail") or "Browser session fill failed."),
            "evidence": {
                **dict(type_result.get("evidence") or {}),
                "label": label,
                "value": value,
                "submitted": submit,
                "cleared_first": clear_first,
                "navigation": (navigation or {}).get("evidence") or {},
                "screenshot_path": screenshot_path,
                "capture_scale": float(capture_evidence.get("scale") or 1.0),
                "confidence": float(location.get("confidence") or 0.0),
                "reason": str(location.get("reason") or ""),
                "matched_text": str(location.get("matched_text") or ""),
                "element_role": str(location.get("element_role") or ""),
                "alternatives": list(location.get("alternatives") or []),
                "semantic_target": dict(preview.get("semantic_target") or {}),
                "locate_attempts": locate_attempts,
                "window_title": str((selected_window or {}).get("window_title") or window_title),
                "process_id": expected_process_id,
                "window_handle": expected_window_handle,
                "window_count": len(windows),
                "post_action": post_action,
                "post_submit": self._classify_registration_post_submit(post_action, clicked_label=label),
            },
            "failure_category": type_result.get("failure_category"),
            },
            label=label,
            recovery_observer=lambda: self._observe_post_action(
                before_screenshot_path=Path(screenshot_path),
                goal=f"Describe the visible browser page after filling `{label}`.",
                context=(
                    f"Filled field: {label}. "
                    f"Value length: {len(value)}. "
                    f"Browser window hint: {window_title_hint or str((selected_window or {}).get('window_title') or 'n/a')}."
                ),
                default_page_hint=str((selected_window or {}).get("window_title") or window_title),
                timeout_seconds=timeout_seconds,
            ),
        )

    def _fill_form(self, preview: dict[str, Any], *, parameters: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
        fields = self._normalize_form_fields(parameters.get("fields") or parameters.get("form_fields") or [])
        navigation_target = str(preview.get("navigation_target") or "").strip()
        window_title_hint = str(preview.get("window_title_hint") or "").strip()
        timeline: list[dict[str, Any]] = []
        if navigation_target:
            navigation_result = self.browser_adapter.execute(
                ToolActionRequest(
                    adapter_name="web_browser",
                    action="open_url",
                    target=navigation_target,
                    policy_approved=True,
                    timeout_seconds=timeout_seconds,
                )
            )
            timeline.append(
                {
                    "step": len(timeline) + 1,
                    "action": "open_url",
                    "label": navigation_target,
                    "type": "navigation",
                    "required": True,
                    "status": str(navigation_result.get("status") or "failed"),
                    "detail": str(navigation_result.get("detail") or "Browser navigation request failed."),
                    "evidence": dict(navigation_result.get("evidence") or {}),
                }
            )
        recovered = self._recover_registration_obstacles(parameters, navigation_target=navigation_target, window_title_hint=window_title_hint, timeout_seconds=timeout_seconds)
        timeline.extend(recovered)
        for index, field in enumerate(fields, start=1):
            result = self._fill_form_field(
                field,
                navigation_target=navigation_target,
                window_title_hint=window_title_hint,
                timeout_seconds=timeout_seconds,
            )
            status = str(result.get("status") or "failed").strip()
            evidence = self._sanitize_field_evidence(dict(result.get("evidence") or {}), field)
            timeline.append(
                {
                    "step": len(timeline) + 1,
                    "action": str(result.get("action") or "fill_field"),
                    "label": field["label"],
                    "type": field["type"],
                    "required": bool(field.get("required")),
                    "status": status,
                    "detail": str(result.get("detail") or ""),
                    "evidence": evidence,
                }
            )
            if status != "completed":
                return {
                    "status": status or "blocked",
                    "detail": f"Registration form fill stopped at `{field['label']}`.",
                    "evidence": {
                        "workflow": "registration_fill_form",
                        "field_count": len(fields),
                        "filled_field_count": max(0, index - 1),
                        "failed_field": self._sanitize_form_field_for_evidence(field),
                        "timeline": timeline,
                        "submission_pending": False,
                    },
                    "failure_category": result.get("failure_category") or "verification_failed",
                }
        submit_label = str(preview.get("submit_label") or "").strip()
        stop_before_submit = bool(preview.get("stop_before_submit", True))
        submission_pending = bool(submit_label and stop_before_submit)
        return {
            "status": "completed",
            "detail": (
                "Registration form fields filled; submit is pending confirmation."
                if submission_pending
                else "Registration form fields filled."
            ),
            "evidence": {
                "workflow": "registration_fill_form",
                "field_count": len(fields),
                "filled_field_count": len(fields),
                "fields": [self._sanitize_form_field_for_evidence(field) for field in fields],
                "timeline": timeline,
                "submit_label": submit_label,
                "stop_before_submit": stop_before_submit,
                "submission_pending": submission_pending,
                "navigation": {"url": navigation_target} if navigation_target else {},
                "window_title_hint": window_title_hint,
            },
        }

    def _fill_form_field(
        self,
        field: dict[str, Any],
        *,
        navigation_target: str,
        window_title_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        field_type = str(field.get("type") or "").strip().lower()
        if field_type in FORM_TEXT_FIELD_TYPES:
            field_preview = {
                "adapter_name": "browser_session",
                "action": "fill_field",
                "target": field["label"],
                "label": field["label"],
                "value": field["value"],
                "window_title_hint": window_title_hint,
                "clear_first": True,
                "submit": False,
                "navigation_target": navigation_target,
                "semantic_target": {
                    key: field[key]
                    for key in ("nearby_text", "ordinal", "disambiguation")
                    if str(field.get(key) or "").strip()
                },
                "goal": f"Locate and fill registration field `{field['label']}`.",
            }
            result = self._fill_field(field_preview, timeout_seconds=timeout_seconds)
            result["action"] = "fill_field"
            return result
        if field_type in FORM_SELECT_FIELD_TYPES:
            result = self._select_form_option(
                field,
                navigation_target=navigation_target,
                window_title_hint=window_title_hint,
                timeout_seconds=timeout_seconds,
            )
            result["action"] = "select_option"
            return result
        if field_type in FORM_CHECKBOX_FIELD_TYPES:
            if field_type == "marketing_checkbox" and not self._should_check_checkbox(field):
                return {
                    "status": "completed",
                    "detail": "Marketing checkbox left unchanged by default.",
                    "action": "skip_checkbox",
                    "evidence": {"label": field["label"], "checked": False, "skipped": True, "policy": "marketing_default_off"},
                }
            result = self._set_form_checkbox(
                field,
                navigation_target=navigation_target,
                window_title_hint=window_title_hint,
                timeout_seconds=timeout_seconds,
            )
            result["action"] = "set_checkbox"
            return result
        return {
            "status": "blocked",
            "detail": f"Registration form blocked unsafe field `{field['label']}` of type `{field_type}`.",
            "evidence": _with_desktop_safety_event(
                {"label": field["label"], "field_type": field_type},
                safety_event="registration_safety_block",
            ),
            "failure_category": "verification_failed",
        }

    def _select_form_option(
        self,
        field: dict[str, Any],
        *,
        navigation_target: str,
        window_title_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        value = str(field.get("value") or "").strip()
        options = [str(item).strip() for item in (field.get("options") or []) if str(item).strip()]
        if not value:
            return {
                "status": "blocked",
                "detail": f"Select field `{field['label']}` requires an option value.",
                "evidence": {"label": field["label"], "field_type": "select"},
                "failure_category": "verification_failed",
            }
        if options and value.lower() not in {item.lower() for item in options}:
            return {
                "status": "blocked",
                "detail": f"Select field `{field['label']}` option `{value}` is not in the allowed option list.",
                "evidence": {"label": field["label"], "value": value, "options": options},
                "failure_category": "verification_failed",
            }
        semantic_target = {
            key: str(field.get(key) or "").strip()
            for key in ("target_role", "name", "testid", "data_testid", "id", "nearby_text", "ordinal", "disambiguation")
            if str(field.get(key) or "").strip()
        }
        if "target_role" not in semantic_target:
            semantic_target["target_role"] = "combobox"
        plan = self._structured_locator_execution_plan(label=field["label"], semantic_target=semantic_target)
        if plan is not None and str(plan.get("lane") or "") == "playwright":
            result = self.playwright_adapter.select_locator(str(plan["selector"]), value)
            return {
                **result,
                "evidence": {
                    **dict(result.get("evidence") or {}),
                    "label": field["label"],
                    "value": value,
                    "options": options,
                    "selector": str(plan["selector"]),
                    "semantic_target": semantic_target,
                    "browser_agent": {"resolver": plan["resolver"]},
                    "model": "playwright",
                    "via": "playwright",
                    "execution_lane": "playwright",
                },
            }
        return self._fill_field(
            {
                "label": field["label"],
                "value": value,
                "window_title_hint": window_title_hint,
                "navigation_target": navigation_target,
                "clear_first": True,
                "submit": False,
                "semantic_target": semantic_target,
            },
            timeout_seconds=timeout_seconds,
        )

    def _set_form_checkbox(
        self,
        field: dict[str, Any],
        *,
        navigation_target: str,
        window_title_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        checked = self._should_check_checkbox(field)
        if not checked:
            return {
                "status": "completed",
                "detail": f"Checkbox `{field['label']}` left unchecked.",
                "evidence": {"label": field["label"], "checked": False, "skipped": True},
            }
        return self._click_text(
            {
                "label": field["label"],
                "window_title_hint": window_title_hint,
                "navigation_target": navigation_target,
                "semantic_target": {"target_role": "checkbox"},
            },
            timeout_seconds=timeout_seconds,
        )

    def _recover_registration_obstacles(
        self,
        parameters: dict[str, Any],
        *,
        navigation_target: str,
        window_title_hint: str,
        timeout_seconds: int,
    ) -> list[dict[str, Any]]:
        timeline: list[dict[str, Any]] = []
        for label_key, action_name in (
            ("cookie_banner_label", "cookie_banner_recovery"),
            ("modal_close_label", "modal_overlay_recovery"),
        ):
            label = str(parameters.get(label_key) or "").strip()
            if not label:
                continue
            result = self._click_text(
                {
                    "label": label,
                    "window_title_hint": window_title_hint,
                    "navigation_target": navigation_target,
                    "semantic_target": {"target_role": "button"},
                },
                timeout_seconds=timeout_seconds,
            )
            timeline.append(
                {
                    "step": len(timeline) + 1,
                    "action": action_name,
                    "label": label,
                    "type": "recovery",
                    "required": False,
                    "status": str(result.get("status") or "failed"),
                    "detail": str(result.get("detail") or ""),
                    "evidence": dict(result.get("evidence") or {}),
                }
            )
        return timeline

    def _browser_windows(self, *, timeout_seconds: int) -> list[dict[str, Any]]:
        result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="list_windows",
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        evidence = dict(result.get("evidence") or {})
        items = [dict(item) for item in (evidence.get("items") or []) if isinstance(item, dict)]
        return [item for item in items if self._is_browser_process_name(str(item.get("process_name") or ""))]

    def _pick_browser_window(self, windows: list[dict[str, Any]], *, hint: str) -> dict[str, Any] | None:
        if not windows:
            return None
        lowered_hint = str(hint or "").strip().lower()
        if lowered_hint:
            for item in windows:
                if lowered_hint in str(item.get("window_title") or "").lower():
                    return item
        return windows[0]

    def _activate_window(self, window_title: str, *, timeout_seconds: int) -> bool:
        if not window_title:
            return False
        try:
            self.gui_adapter.execute(
                ToolActionRequest(
                    adapter_name="gui",
                    action="activate_window",
                    target=window_title,
                    policy_approved=True,
                    timeout_seconds=timeout_seconds,
                )
            )
            return True
        except Exception:
            return False

    def _prepare_browser_context(
        self,
        *,
        navigation_target: str,
        window_title_hint: str,
        timeout_seconds: int,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]], dict[str, Any] | None]:
        windows = self._browser_windows(timeout_seconds=timeout_seconds)
        hint = window_title_hint or self._default_window_hint(navigation_target)
        selected_window = self._pick_browser_window(windows, hint=hint)
        navigation: dict[str, Any] | None = None
        if navigation_target:
            if selected_window is not None:
                active_window_title = str(selected_window.get("window_title") or "").strip()
                if active_window_title:
                    activated = self._activate_window(active_window_title, timeout_seconds=timeout_seconds)
                    if activated:
                        time.sleep(0.3)
                    try:
                        navigation = self.gui_adapter.execute(
                            ToolActionRequest(
                                adapter_name="gui",
                                action="send_keys",
                                target=active_window_title,
                                parameters={
                                    "keys": f"^l{navigation_target}{{ENTER}}",
                                    "pause_ms": 350,
                                    "allow_active_window_fallback": True,
                                },
                                policy_approved=True,
                                timeout_seconds=timeout_seconds,
                            )
                        )
                    except Exception:
                        navigation = None
            if navigation is None:
                navigation = self.browser_adapter.execute(
                    ToolActionRequest(
                        adapter_name="web_browser",
                        action="open_url",
                        target=navigation_target,
                        policy_approved=True,
                        timeout_seconds=timeout_seconds,
                    )
                )
            time.sleep(2.0)
        windows = self._browser_windows(timeout_seconds=timeout_seconds)
        selected_window = self._pick_browser_window(windows, hint=hint)
        if selected_window is not None:
            self._activate_window(str(selected_window.get("window_title") or ""), timeout_seconds=timeout_seconds)
            time.sleep(0.3)
        return navigation, windows, selected_window

    def _locate_browser_target(
        self,
        *,
        target_label: str,
        navigation_target: str,
        window_title_hint: str,
        locate_context: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        navigation, windows, selected_window = self._prepare_browser_context(
            navigation_target=navigation_target,
            window_title_hint=window_title_hint,
            timeout_seconds=timeout_seconds,
        )
        capture = self._capture_browser_screenshot(timeout_seconds=timeout_seconds)
        screenshot_path = str((((capture.get("evidence") or {}).get("screenshot_path")) or "")).strip()
        location = self.inspector.locate_click_target(
            image_path=Path(screenshot_path),
            target_label=target_label,
            context=locate_context.format(
                window_hint=str((selected_window or {}).get("window_title") or window_title_hint or "n/a")
            ),
        )
        if bool(location.get("supported")) and bool(location.get("found")):
            return {
                "navigation": navigation,
                "windows": windows,
                "selected_window": selected_window,
                "capture": capture,
                "screenshot_path": screenshot_path,
                "location": location,
                "locate_attempts": 1,
            }
        time.sleep(0.4)
        _, retry_windows, retry_selected_window = self._prepare_browser_context(
            navigation_target="",
            window_title_hint=str((selected_window or {}).get("window_title") or window_title_hint).strip(),
            timeout_seconds=timeout_seconds,
        )
        retry_capture = self._capture_browser_screenshot(timeout_seconds=timeout_seconds)
        retry_screenshot_path = str((((retry_capture.get("evidence") or {}).get("screenshot_path")) or "")).strip()
        retry_location = self.inspector.locate_click_target(
            image_path=Path(retry_screenshot_path),
            target_label=target_label,
            context=locate_context.format(
                window_hint=str((retry_selected_window or {}).get("window_title") or window_title_hint or "n/a")
            ),
        )
        return {
            "navigation": navigation,
            "windows": retry_windows or windows,
            "selected_window": retry_selected_window or selected_window,
            "capture": retry_capture,
            "screenshot_path": retry_screenshot_path,
            "location": retry_location,
            "locate_attempts": 2,
        }

    def _target_locate_context(self, *, base_context: str, semantic_target: dict[str, Any]) -> str:
        parts = [base_context]
        target_role = str(semantic_target.get("target_role") or "").strip()
        nearby_text = str(semantic_target.get("nearby_text") or "").strip()
        ordinal = str(semantic_target.get("ordinal") or "").strip()
        disambiguation = str(semantic_target.get("disambiguation") or "").strip()
        expected_text = str(semantic_target.get("expected_text") or "").strip()
        if target_role:
            parts.append(f"Expected element role: {target_role}.")
        if nearby_text:
            parts.append(f"Prefer the target nearest this visible text: {nearby_text}.")
        if ordinal:
            parts.append(f"Ordinal hint among similar matches: {ordinal}.")
        if expected_text:
            parts.append(f"Expected exact/nearby text: {expected_text}.")
        if disambiguation:
            parts.append(f"Disambiguation rule: {disambiguation}.")
        if len(parts) > 1:
            parts.append("If multiple visible targets still match, mark the result as ambiguous instead of guessing.")
        return " ".join(parts)

    def _ambiguous_target_block(
        self,
        *,
        label: str,
        navigation: dict[str, Any] | None,
        screenshot_path: str,
        location: dict[str, Any],
        locate_attempts: int,
        semantic_target: dict[str, Any],
    ) -> dict[str, Any] | None:
        confidence = float(location.get("confidence") or 0.0)
        if not bool(location.get("ambiguous")) or confidence >= 0.75:
            return None
        return {
            "status": "blocked",
            "detail": f"Refused to act on `{label}` because multiple visible targets still match.",
            "evidence": _with_desktop_safety_event(
                {
                    "label": label,
                    "navigation": (navigation or {}).get("evidence") or {},
                    "screenshot_path": screenshot_path,
                    "confidence": confidence,
                    "reason": str(location.get("reason") or ""),
                    "matched_text": str(location.get("matched_text") or ""),
                    "element_role": str(location.get("element_role") or ""),
                    "alternatives": list(location.get("alternatives") or []),
                    "semantic_target": semantic_target,
                    "locate_attempts": locate_attempts,
                },
                safety_event="ambiguous_target",
            ),
            "failure_category": "verification_failed",
        }

    def _capture_browser_screenshot(self, *, timeout_seconds: int) -> dict[str, Any]:
        return self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="capture_screen",
                parameters={"max_width": 1440, "max_height": 900},
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )

    def _observe_post_action(
        self,
        *,
        before_screenshot_path: Path,
        goal: str,
        context: str,
        default_page_hint: str,
        timeout_seconds: int,
    ) -> dict[str, Any]:
        time.sleep(0.5)
        capture = self._capture_browser_screenshot(timeout_seconds=timeout_seconds)
        if str(capture.get("status") or "").strip() != "completed":
            return {
                "observed": False,
                "ui_changed": False,
                "detail": str(capture.get("detail") or "Post-action capture failed."),
                "failure_category": capture.get("failure_category"),
            }
        screenshot_path = Path(str((((capture.get("evidence") or {}).get("screenshot_path")) or "")).strip())
        changed = self._screenshot_signature(before_screenshot_path) != self._screenshot_signature(screenshot_path)
        inspection = self.inspector.describe_screen(
            image_path=screenshot_path,
            goal=goal,
            context=context,
        )
        if not bool(inspection.get("supported")):
            ocr_result = self._ocr_screenshot(screenshot_path, timeout_seconds=timeout_seconds)
            ocr_text = str(ocr_result.get("text") or "").strip()
            return {
                "observed": bool(changed or ocr_text),
                "ui_changed": bool(changed),
                "screenshot_path": str(screenshot_path),
                "summary": "",
                "visible_text": ocr_text,
                "page_hint": default_page_hint,
                "confidence": float(ocr_result.get("confidence") or 0.0),
                "model": str(ocr_result.get("engine") or inspection.get("model") or "windows_ocr"),
                "detail": str(inspection.get("detail") or ocr_result.get("detail") or ""),
            }
        summary = str(inspection.get("summary") or "").strip()
        visible_text = str(inspection.get("visible_text") or "").strip()
        return {
            "observed": bool(changed or summary or visible_text),
            "ui_changed": bool(changed),
            "screenshot_path": str(screenshot_path),
            "summary": summary,
            "visible_text": visible_text,
            "page_hint": str(inspection.get("page_hint") or default_page_hint),
            "confidence": float(inspection.get("confidence") or 0.0),
            "model": str(inspection.get("model") or ""),
            "form_controls": [str(item) for item in (inspection.get("form_controls") or []) if str(item).strip()],
            "modal_or_banner": str(inspection.get("modal_or_banner") or ""),
            "safety_cues": [str(item) for item in (inspection.get("safety_cues") or []) if str(item).strip()],
            "validation_errors": [str(item) for item in (inspection.get("validation_errors") or []) if str(item).strip()],
            "detail": "",
        }

    def _screen_point_from_location(
        self,
        location: dict[str, Any],
        capture_evidence: dict[str, Any],
    ) -> tuple[int, int]:
        scale = float(capture_evidence.get("scale") or 1.0)
        click_x = int(location.get("x") or 0)
        click_y = int(location.get("y") or 0)
        if scale > 0 and scale < 1.0:
            click_x = int(round(click_x / scale))
            click_y = int(round(click_y / scale))
        return click_x, click_y

    def _screenshot_signature(self, image_path: Path) -> str:
        try:
            return hashlib.sha256(image_path.read_bytes()).hexdigest()
        except OSError:
            return ""

    def _default_window_hint(self, target: str) -> str:
        parsed = urllib.parse.urlparse(target)
        host = str(parsed.netloc or "").strip().lower()
        if host.startswith("www."):
            host = host[4:]
        return host

    def _is_browser_process_name(self, process_name: str) -> bool:
        normalized = str(process_name or "").strip().lower()
        return normalized in WINDOWED_BROWSER_EXECUTABLES or normalized == "iexplore"

    def _ocr_screenshot(self, image_path: Path, *, timeout_seconds: int) -> dict[str, Any]:
        result = self.gui_adapter.execute(
            ToolActionRequest(
                adapter_name="gui",
                action="ocr_image",
                parameters={"image_path": str(image_path)},
                policy_approved=True,
                timeout_seconds=timeout_seconds,
            )
        )
        if str(result.get("status") or "").strip() != "completed":
            return {
                "supported": False,
                "detail": str(result.get("detail") or "GUI OCR failed."),
                "engine": "windows_ocr",
            }
        evidence = dict(result.get("evidence") or {})
        text = str(evidence.get("text") or "").strip()
        return {
            "supported": bool(text),
            "text": text[:12000],
            "line_count": int(evidence.get("line_count") or 0),
            "engine": str(evidence.get("engine") or "windows_ocr"),
            "confidence": 0.6,
        }
