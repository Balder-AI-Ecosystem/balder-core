from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable

from ..schemas.result_schema import BrowserActionResult
from ..schemas.session_schema import BrowserDomainPolicy, BrowserProfileSettings
from ..safety.file_policy import BrowserFileAccessRequest, evaluate_browser_file_access
from ..safety.profile_access import evaluate_profile_access


def playwright_available() -> bool:
    try:
        import playwright  # noqa: F401

        return True
    except ImportError:
        return False


class PlaywrightExecutionAdapter:
    """Sync Playwright adapter with an explicit lifecycle contract.

    The adapter still supports the old injected ``page_factory`` tests, but it can now also hold
    a page/context across a browser session and emit normalized action results.
    """

    def __init__(
        self,
        *,
        page_factory: Callable[[], Any] | None = None,
        context_factory: Callable[[], Any] | None = None,
        profile: BrowserProfileSettings | None = None,
        domain_policy: BrowserDomainPolicy | None = None,
        profile_audit_records_dir: Path | None = None,
        file_access_allowed_roots: list[str | Path] | None = None,
    ) -> None:
        self._page_factory = page_factory
        self._context_factory = context_factory
        self.profile = profile or BrowserProfileSettings()
        self.domain_policy = domain_policy or BrowserDomainPolicy()
        self.profile_audit_records_dir = profile_audit_records_dir
        self.file_access_allowed_roots = list(file_access_allowed_roots or [])
        self._context: Any | None = None
        self._page: Any | None = None
        self._started = False
        self._profile_access_confirmed = False

    @property
    def started(self) -> bool:
        return self._started

    def start(self, *, profile_access_confirmed: bool = False) -> dict[str, Any]:
        self._profile_access_confirmed = bool(profile_access_confirmed)
        profile_decision = evaluate_profile_access(
            self.profile,
            user_confirmed=self._profile_access_confirmed,
            audit_records_dir=self.profile_audit_records_dir,
        )
        if not profile_decision.allowed:
            return {
                "status": "awaiting_confirmation",
                "detail": "Authenticated browser profile access requires confirmation.",
                "evidence": {
                    "reason": profile_decision.reason,
                    "profile": profile_decision.sanitized_profile,
                },
            }
        if self._context_factory is not None and self._context is None:
            self._context = self._context_factory()
        if self._page_factory is not None and self._page is None:
            self._page = self._page_factory()
        self._started = self._context is not None or self._page is not None
        return {
            "status": "completed" if self._started else "blocked",
            "detail": "playwright session started" if self._started else "no page/context factory configured",
            "evidence": {
                "keep_alive": self.profile.keep_alive,
                "profile": profile_decision.sanitized_profile,
                "profile_audit_path": profile_decision.audit_record_path,
            },
        }

    def connect(self, *, page: Any | None = None, context: Any | None = None) -> dict[str, Any]:
        if context is not None:
            self._context = context
        if page is not None:
            self._page = page
        self._started = self._context is not None or self._page is not None
        return {
            "status": "completed" if self._started else "blocked",
            "detail": "playwright session connected" if self._started else "no page/context supplied",
            "evidence": {"has_page": self._page is not None, "has_context": self._context is not None},
        }

    def reconnect(self) -> dict[str, Any]:
        self._page = None
        self._context = None
        self._started = False
        return self.start()

    def stop(self) -> dict[str, Any]:
        closed: list[str] = []
        if self._context is not None and not self.profile.keep_alive:
            close = getattr(self._context, "close", None)
            if callable(close):
                close()
                closed.append("context")
        self._page = None
        self._context = None
        self._started = False
        return {"status": "completed", "detail": "playwright session stopped", "evidence": {"closed": closed}}

    def _require_page(self) -> Any:
        if self._page is not None:
            return self._page
        if self._context is not None:
            pages = getattr(self._context, "pages", None)
            if pages:
                self._page = pages[0]
                return self._page
        if self._page_factory is None:
            raise RuntimeError(
                "Playwright page_factory is not configured. "
                "Install playwright and inject a page_factory when integrating."
            )
        self._page = self._page_factory()
        self._started = True
        return self._page

    def current_page_info(self) -> dict[str, Any]:
        page = self._require_page()
        return {
            "url": str(getattr(page, "url", "") or ""),
            "title": self._safe_title(page),
        }

    def list_tabs(self) -> list[dict[str, Any]]:
        if self._context is None:
            page = self._page if self._page is not None else None
            if page is None and self._page_factory is not None:
                page = self._require_page()
            return [self._page_info(page, index=0)] if page is not None else []
        pages = list(getattr(self._context, "pages", []) or [])
        return [self._page_info(page, index=index) for index, page in enumerate(pages)]

    def navigate(self, url: str, *, wait_until: str = "domcontentloaded") -> dict[str, Any]:
        if not self.domain_policy.is_allowed(url):
            return BrowserActionResult(
                status="blocked",
                detail=f"Navigation blocked by domain policy: {url}",
                evidence={"url": url},
            ).to_tool_result()
        start = time.monotonic()
        page = self._require_page()
        goto = getattr(page, "goto", None)
        if not callable(goto):
            return BrowserActionResult.failed("playwright page does not support goto").to_tool_result()
        response = goto(url, wait_until=wait_until)
        return BrowserActionResult.completed(
            f"navigated to {url}",
            evidence={"url": url, "response": str(response or "")},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    def click_locator(self, selector: str) -> dict[str, Any]:
        start = time.monotonic()
        page = self._require_page()
        page.click(selector)
        return BrowserActionResult.completed(
            f"clicked {selector}",
            evidence={"selector": selector, "via": "playwright"},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    def fill_locator(self, selector: str, text: str) -> dict[str, Any]:
        start = time.monotonic()
        page = self._require_page()
        page.fill(selector, text)
        return BrowserActionResult.completed(
            f"filled {selector}",
            evidence={"selector": selector, "via": "playwright", "sensitive_data_redacted": True},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    def select_locator(self, selector: str, value: str) -> dict[str, Any]:
        start = time.monotonic()
        page = self._require_page()
        page.select_option(selector, value=value)
        return BrowserActionResult.completed(
            f"selected {value} in {selector}",
            evidence={"selector": selector, "value": value, "via": "playwright"},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    def upload_file(
        self,
        selector: str,
        path: str,
        *,
        allowed_roots: list[str | Path] | None = None,
        allowed_extensions: list[str] | None = None,
        max_bytes: int | None = None,
        user_confirmed: bool = False,
    ) -> dict[str, Any]:
        start = time.monotonic()
        roots = list(allowed_roots or self.file_access_allowed_roots or [Path.cwd()])
        decision = evaluate_browser_file_access(
            BrowserFileAccessRequest(
                operation="upload",
                path=path,
                allowed_roots=roots,
                downloads_path=self.profile.downloads_path or None,
                allowed_extensions=list(allowed_extensions or []),
                max_bytes=max_bytes,
                user_confirmed=user_confirmed,
            )
        )
        if not decision.allowed:
            status = "awaiting_confirmation" if decision.reason == "confirmation_required" else "blocked"
            return {
                "status": status,
                "detail": f"file upload blocked: {decision.reason}",
                "evidence": decision.to_evidence(),
                "duration_ms": self._elapsed_ms(start),
            }
        page = self._require_page()
        set_input_files = getattr(page, "set_input_files", None)
        if not callable(set_input_files):
            return BrowserActionResult.failed("playwright page does not support set_input_files").to_tool_result()
        set_input_files(selector, decision.resolved_path)
        return BrowserActionResult.completed(
            f"uploaded file to {selector}",
            evidence={"selector": selector, **decision.to_evidence()},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    def screenshot(self, path: str | None = None) -> dict[str, Any]:
        start = time.monotonic()
        page = self._require_page()
        kwargs = {"path": path} if path else {}
        result = page.screenshot(**kwargs)
        return BrowserActionResult.completed(
            "captured screenshot",
            evidence={"path": path or "", "bytes": len(result or b"") if isinstance(result, bytes) else 0},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    def wait_for_load_state(self, state: str = "domcontentloaded", *, timeout_ms: int | None = None) -> dict[str, Any]:
        start = time.monotonic()
        page = self._require_page()
        wait = getattr(page, "wait_for_load_state", None)
        if not callable(wait):
            return BrowserActionResult.failed("playwright page does not support wait_for_load_state").to_tool_result()
        kwargs: dict[str, Any] = {"state": state}
        if timeout_ms is not None:
            kwargs["timeout"] = int(timeout_ms)
        wait(**kwargs)
        return BrowserActionResult.completed(
            f"waited for load state {state}",
            evidence={"state": state},
            duration_ms=self._elapsed_ms(start),
        ).to_tool_result()

    @staticmethod
    def _elapsed_ms(start: float) -> int:
        return max(0, int((time.monotonic() - start) * 1000))

    @staticmethod
    def _safe_title(page: Any) -> str:
        title = getattr(page, "title", None)
        if callable(title):
            try:
                return str(title() or "")
            except Exception:
                return ""
        return str(title or "")

    def _page_info(self, page: Any, *, index: int) -> dict[str, Any]:
        return {
            "index": index,
            "url": str(getattr(page, "url", "") or ""),
            "title": self._safe_title(page),
            "active": page is self._page,
        }
