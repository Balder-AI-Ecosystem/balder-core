import shutil
import uuid
import unittest

from ecosystem.config import get_settings
from ecosystem.domains.desktop_control.software_tool_models import ToolActionRequest
from ecosystem.domains.office import OfficeAssistantModule
from ecosystem.runtime.browser_mission import (
    BrowserMissionExecutor,
    BrowserMissionPlan,
    classify_browser_mission_failure,
)
from tests.office.test_office_assistant_module import _FakeGoogleWorkspaceManager


class BrowserMissionTests(unittest.IsolatedAsyncioTestCase):
    def _make_module(self):
        settings = get_settings()
        root = settings.tmp_dir / f"browser_mission_{uuid.uuid4().hex}"
        state_dir = root / "state"
        outputs_dir = root / "outputs"
        state_dir.mkdir(parents=True, exist_ok=True)
        outputs_dir.mkdir(parents=True, exist_ok=True)
        office = OfficeAssistantModule(
            state_dir=state_dir,
            outputs_dir=outputs_dir,
            google_workspace_manager=_FakeGoogleWorkspaceManager(),
        )
        return root, office

    async def test_executor_replans_after_target_not_found_and_writes_drive_report(self) -> None:
        root, office = self._make_module()
        try:
            calls: list[tuple[str, str]] = []

            async def fake_execute(request: ToolActionRequest) -> dict:
                calls.append((request.action, str(request.target or "")))
                if len(calls) == 1:
                    return {
                        "status": "blocked",
                        "detail": "Could not locate a clickable target for `Group ABC`.",
                        "failure_category": "verification_failed",
                        "evidence": {"reason": "option_not_found"},
                    }
                return {
                    "status": "completed",
                    "detail": "Fetched matching search results for Group ABC.",
                    "evidence": {"source": str(request.target or "")},
                }

            executor = BrowserMissionExecutor(execute_request=fake_execute, office_module=office)
            plan = BrowserMissionPlan(
                goal="Find Facebook group information and create a report.",
                subject="Group ABC",
                platform="facebook",
                primary_request=ToolActionRequest(
                    adapter_name="browser_session",
                    action="follow_link",
                    target="Group ABC",
                    policy_approved=True,
                ),
                report_title="Group ABC Mission Report",
                report_file_name="group-abc-mission-report.md",
            )

            payload = await executor.run(plan, session_id="browser-mission")

            self.assertEqual(payload["status"], "completed")
            self.assertGreaterEqual(len(payload["attempts"]), 2)
            self.assertEqual(payload["attempts"][0]["failure"]["kind"], "target_not_found")
            self.assertEqual(payload["report"]["drive_write_status"], "completed")
            self.assertEqual(payload["report"]["drive_file"]["name"], "group-abc-mission-report.md")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_classify_browser_mission_failure_maps_not_found(self) -> None:
        payload = classify_browser_mission_failure(
            {
                "status": "blocked",
                "detail": "Could not locate a fillable target for `Group ABC`.",
                "failure_category": "verification_failed",
                "evidence": {"reason": "option_not_found"},
            }
        )
        self.assertEqual(payload["kind"], "target_not_found")

    async def test_executor_replans_after_browser_service_failure(self) -> None:
        root, office = self._make_module()
        try:
            calls: list[tuple[str, str]] = []

            async def fake_execute(request: ToolActionRequest) -> dict:
                calls.append((request.adapter_name, request.action))
                if len(calls) == 1:
                    return {
                        "status": "failed",
                        "detail": "Browser fetch failed: [WinError 10061] No connection could be made because the target machine actively refused it",
                        "failure_category": "external_service",
                        "evidence": {},
                    }
                return {
                    "status": "completed",
                    "detail": "Prepared public search results for Group ABC.",
                    "evidence": {"query": "site:facebook.com/groups Group ABC"},
                }

            executor = BrowserMissionExecutor(execute_request=fake_execute, office_module=office)
            plan = BrowserMissionPlan(
                goal="Find Facebook group information and create a report.",
                subject="Group ABC",
                platform="facebook",
                primary_request=ToolActionRequest(
                    adapter_name="web_browser",
                    action="fetch",
                    target="https://www.facebook.com/search/groups?q=Group+ABC",
                    policy_approved=True,
                ),
                report_title="Group ABC Mission Report",
                report_file_name="group-abc-mission-report.md",
                write_report_to_drive=False,
            )

            payload = await executor.run(plan, session_id="browser-mission")

            self.assertEqual(payload["status"], "completed")
            self.assertEqual(calls[0], ("web_browser", "fetch"))
            self.assertEqual(calls[1], ("web_search", "search_web"))
            self.assertEqual(payload["attempts"][0]["failure"]["kind"], "external_service")
        finally:
            shutil.rmtree(root, ignore_errors=True)
