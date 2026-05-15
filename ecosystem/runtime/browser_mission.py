from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable
from urllib.parse import quote_plus

from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest


BrowserExecutor = Callable[[ToolActionRequest], Awaitable[dict[str, Any]]]


@dataclass
class BrowserMissionPlan:
    goal: str
    subject: str
    primary_request: ToolActionRequest
    report_title: str
    platform: str = "web"
    fallback_requests: list[ToolActionRequest] = field(default_factory=list)
    report_document_type: str = "memo"
    report_tone: str = "analytical"
    write_report_to_drive: bool = True
    drive_parent_id: str = ""
    report_file_name: str = ""


def classify_browser_mission_failure(result: dict[str, Any]) -> dict[str, str]:
    payload = dict(result or {})
    evidence = dict(payload.get("evidence") or {})
    detail = str(payload.get("detail") or "").strip()
    failure_category = str(payload.get("failure_category") or "").strip()
    reason = str(evidence.get("reason") or "").strip().lower()
    normalized_detail = detail.lower()
    if failure_category == "desktop_session_unavailable" or ("session" in normalized_detail and "unavailable" in normalized_detail):
        return {"kind": "browser_unavailable", "detail": detail}
    if "captcha" in normalized_detail or "recaptcha" in normalized_detail:
        return {"kind": "challenge_blocked", "detail": detail}
    if "login" in normalized_detail or "sign in" in normalized_detail or "dang nhap" in normalized_detail:
        return {"kind": "auth_required", "detail": detail}
    if reason in {"option_not_found", "not_found"} or "could not locate" in normalized_detail or "not found" in normalized_detail:
        return {"kind": "target_not_found", "detail": detail}
    if reason == "ambiguous" or "multiple visible targets" in normalized_detail:
        return {"kind": "ambiguous_target", "detail": detail}
    return {"kind": failure_category or "execution_failed", "detail": detail}


def plan_browser_recovery_requests(plan: BrowserMissionPlan, failure: dict[str, str]) -> list[ToolActionRequest]:
    failure_kind = str(failure.get("kind") or "").strip()
    if failure_kind not in {"target_not_found", "external_service", "browser_unavailable"}:
        return []
    subject = str(plan.subject or "").strip()
    if not subject:
        return []
    encoded = quote_plus(subject)
    requests: list[ToolActionRequest] = []
    if str(plan.platform or "").strip().lower() == "facebook":
        requests.extend(
            [
                ToolActionRequest(
                    adapter_name="web_search",
                    action="search_web",
                    target=f"site:facebook.com/groups {subject}",
                    parameters={"source": "duckduckgo"},
                    policy_approved=True,
                    timeout_seconds=30,
                ),
            ]
        )
        if failure_kind == "target_not_found":
            requests.insert(
                0,
                ToolActionRequest(
                    adapter_name="web_browser",
                    action="open_url",
                    target=f"https://www.facebook.com/search/groups?q={encoded}",
                    policy_approved=True,
                    timeout_seconds=30,
                ),
            )
    return requests


class BrowserMissionExecutor:
    def __init__(self, *, execute_request: BrowserExecutor, office_module) -> None:
        self._execute_request = execute_request
        self._office_module = office_module

    async def run(
        self,
        plan: BrowserMissionPlan,
        *,
        session_id: str | None = None,
        context_scope: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        queue = [plan.primary_request, *list(plan.fallback_requests or [])]
        attempts: list[dict[str, Any]] = []
        recovery_added = False
        success_result: dict[str, Any] | None = None
        while queue:
            request = queue.pop(0)
            result = dict(await self._execute_request(request))
            failure = classify_browser_mission_failure(result)
            attempts.append(
                {
                    "request": {
                        "adapter_name": request.adapter_name,
                        "action": request.action,
                        "target": request.target,
                        "parameters": dict(request.parameters or {}),
                    },
                    "status": str(result.get("status") or ""),
                    "detail": str(result.get("detail") or ""),
                    "failure": failure,
                }
            )
            if str(result.get("status") or "") == "completed":
                success_result = result
                break
            if not recovery_added:
                queue.extend(plan_browser_recovery_requests(plan, failure))
                recovery_added = True
        report_payload = self._office_module.compose_document(
            title=plan.report_title,
            brief=self._build_report_brief(plan, attempts, success_result),
            document_type=plan.report_document_type,
            tone=plan.report_tone,
            source="browser_mission",
            context_scope=context_scope or {"session_id": session_id},
            evidence_artifacts=[],
            write_to_drive=bool(plan.write_report_to_drive),
            drive_parent_id=str(plan.drive_parent_id or ""),
            drive_file_name=str(plan.report_file_name or "").strip() or f"{plan.report_title}.md",
            timeout_seconds=20,
        )
        return {
            "status": "completed" if success_result is not None else "failed",
            "detail": (
                f"Browser mission completed for `{plan.subject}`."
                if success_result is not None
                else f"Browser mission failed for `{plan.subject}` after {len(attempts)} attempt(s)."
            ),
            "goal": plan.goal,
            "subject": plan.subject,
            "attempts": attempts,
            "result": dict(success_result or {}),
            "report": report_payload,
        }

    @staticmethod
    def _build_report_brief(
        plan: BrowserMissionPlan,
        attempts: list[dict[str, Any]],
        success_result: dict[str, Any] | None,
    ) -> str:
        lines = [
            f"Goal: {plan.goal}",
            f"Subject: {plan.subject}",
            "",
            "Attempt log:",
        ]
        for index, item in enumerate(attempts, start=1):
            request = dict(item.get("request") or {})
            lines.append(
                f"{index}. {request.get('adapter_name')}.{request.get('action')} -> "
                f"{item.get('status') or 'unknown'} | {item.get('detail') or ''}".strip()
            )
            failure = dict(item.get("failure") or {})
            if failure.get("kind"):
                lines.append(f"   Failure kind: {failure.get('kind')}")
        lines.extend(
            [
                "",
                "Outcome:",
                str((success_result or {}).get("detail") or "Mission did not reach a completed browser step."),
            ]
        )
        return "\n".join(lines).strip()
