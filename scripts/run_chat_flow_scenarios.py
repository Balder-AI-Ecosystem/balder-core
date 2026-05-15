from __future__ import annotations

import asyncio
import re
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCENARIO_MD = ROOT / "docs" / "deferred" / "gemma4_e2e_test_scenarios.md"
REPORT_MD = ROOT / "docs" / "deferred" / "jarvis_scenario_test_report.md"


@dataclass
class Scenario:
    scenario_id: str
    title: str
    users: list[str] = field(default_factory=list)
    expected: str = ""


class FakeOfficeAssistantModule:
    def __init__(self, *args, **kwargs) -> None:
        pass

    def send_email(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "recipient": kwargs.get("recipient", "unknown@example.com"),
            "subject": kwargs.get("subject", "(No subject)"),
            "message_id": "stub-msg-001",
            "detail": "stub: send_email simulated",
        }

    def create_calendar_event(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "summary": kwargs.get("summary", "Untitled event"),
            "start": kwargs.get("start", "2026-04-18T14:00:00+07:00"),
            "end": kwargs.get("end", "2026-04-18T15:00:00+07:00"),
            "html_link": "https://calendar.google.com/event?stub=1",
            "detail": "stub: create_calendar_event simulated",
        }

    def create_reminder(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "title": kwargs.get("title", "Untitled reminder"),
            "due_at": kwargs.get("due_at", "2026-04-18T17:00:00+07:00"),
            "priority": kwargs.get("priority", "normal"),
            "detail": "stub: create_reminder simulated",
        }

    def email_triage(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "total": 12,
            "urgent": 3,
            "normal": 7,
            "spam": 2,
            "detail": "stub: email_triage simulated",
            "emails": [
                {"subject": "[Urgent] Sprint blocker", "sender": "lead@company.com", "priority": "urgent"},
                {"subject": "Meeting reminder", "sender": "calendar@company.com", "priority": "normal"},
            ],
        }

    def draft_reply(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "draft": {
                "recipient": kwargs.get("recipient", "boss@company.com"),
                "subject": kwargs.get("subject", "Re: Project deadline"),
                "body_text": "Da nhan duoc. Toi se hoan thanh truoc thu 6.",
            },
            "detail": "stub: draft_reply simulated",
        }

    def drive_summary(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "summary": "Stub drive summary",
            "detail": "stub: drive_summary simulated",
            "highlights": ["Doanh thu tang", "Chi phi van hanh giam"],
        }

    def calendar_agenda(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "event_count": 2,
            "events": [
                {"summary": "Daily Standup", "start": "09:00"},
                {"summary": "Sprint Review", "start": "14:00"},
            ],
            "detail": "stub: calendar_agenda simulated",
        }

    def meeting_prep(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "agenda": ["Review goal", "Blockers", "Next sprint"],
            "detail": "stub: meeting_prep simulated",
        }

    def meeting_notes_summary(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "summary": "Stub meeting notes summary",
            "detail": "stub: meeting_notes_summary simulated",
        }

    def compose_document(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "title": kwargs.get("title", "Proposal"),
            "content": "Stub document content",
            "detail": "stub: compose_document simulated",
        }

    def daily_brief(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "detail": "stub: daily_brief simulated",
            "emails_unread": 5,
            "meetings_today": 2,
            "pending_tasks": 4,
        }

    def email_stats_today(self, **kwargs) -> dict[str, Any]:
        return {
            "status": "completed",
            "total": 12,
            "urgent": 3,
            "normal": 7,
            "spam": 2,
            "detail": "stub: email_stats_today simulated",
        }


def parse_scenarios(md_text: str) -> list[Scenario]:
    scenarios: list[Scenario] = []
    current: Scenario | None = None

    scenario_re = re.compile(r"^##\s+Scenario\s+([0-9]+\.[0-9]+):\s*(.+)$")
    user_re = re.compile(r'^\*\*User(?:\s*\(Turn\s*\d+\))?:\*\*\s*"(.*)"\s*$')
    expected_re = re.compile(r"^\*\*Kỳ vọng:\*\*\s*(.+)$")

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        m = scenario_re.match(line)
        if m:
            if current is not None:
                scenarios.append(current)
            current = Scenario(scenario_id=m.group(1), title=m.group(2).strip())
            continue

        if current is None:
            continue

        um = user_re.match(line)
        if um:
            current.users.append(um.group(1).strip())
            continue

        em = expected_re.match(line)
        if em:
            current.expected = em.group(1).strip()

    if current is not None:
        scenarios.append(current)

    return scenarios


def trim_text(text: str, limit: int = 500) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def analyze_expectation(expected: str, result: dict[str, Any] | None) -> list[str]:
    issues: list[str] = []
    if not result:
        issues.append("No result payload returned.")
        return issues

    content = str(result.get("content") or "")
    pending = result.get("pending_action")

    lowered_expected = expected.lower()
    lowered_content = content.lower()

    if "hỏi xác nhận" in lowered_expected or "chờ xác nhận" in lowered_expected:
        if not pending and "xac nhan" not in lowered_content:
            issues.append("Expected confirmation gate, but no pending_action and no confirmation text detected.")

    if "không có feed news real-time" in lowered_expected:
        if "real-time" not in lowered_content and "khong" not in lowered_content:
            issues.append("Expected live-news guard behavior not detected in response content.")

    if "không" in lowered_expected and "không" in lowered_content:
        pass

    if not content.strip():
        issues.append("Empty response content.")

    return issues


async def main() -> int:
    # Safe monkeypatch to prevent destructive/real external side effects during scenario replay.
    from ecosystem.runtime import office_turns
    from ecosystem.runtime.orchestrator import run_turn
    from ecosystem.skills import get_execution_lab_module_class

    ExecutionLabModule = get_execution_lab_module_class()

    office_turns.OfficeAssistantModule = FakeOfficeAssistantModule

    async def fake_execute_tool_action_async(self, request):
        adapter_name = str(getattr(request, "adapter_name", "unknown") or "unknown")
        action = str(getattr(request, "action", "unknown") or "unknown")
        target = getattr(request, "target", None)
        confirmed = bool(getattr(request, "confirmed", False))

        if "submit" in action and not confirmed:
            return {
                "status": "needs_confirmation",
                "detail": "stub: desktop submit requires confirmation",
                "pending_action": {
                    "control_mode": "desktop",
                    "action": "registration_submit_confirmation",
                    "status": "awaiting_confirmation",
                    "summary": "Submit form",
                    "adapter_name": adapter_name,
                    "tool_action": action,
                    "target": target,
                    "parameters": {},
                    "confirmation_token": "stub-confirm-001",
                },
            }

        return {
            "status": "completed",
            "detail": "stub: desktop/web action simulated",
            "adapter_name": adapter_name,
            "action": action,
            "target": target,
            "confirmed": confirmed,
        }

    async def fake_run_lab_goal(self, goal, *, client, context, runner):
        return (
            "[stub lab] Experiment simulated successfully. "
            f"Goal: {trim_text(str(goal), 160)}"
        )

    ExecutionLabModule.execute_tool_action_async = fake_execute_tool_action_async
    ExecutionLabModule.run_lab_goal = fake_run_lab_goal

    scenarios = parse_scenarios(SCENARIO_MD.read_text(encoding="utf-8"))

    lines: list[str] = []
    lines.append("# JARVIS Scenario Test Report")
    lines.append("")
    lines.append("- Source: docs/deferred/gemma4_e2e_test_scenarios.md")
    lines.append("- Mode: Safe replay with stubbed side-effect actions (office/desktop/web/lab)")
    lines.append("")

    passed = 0
    failed = 0

    for idx, scenario in enumerate(scenarios, start=1):
        lines.append(f"## Scenario {scenario.scenario_id}: {scenario.title}")
        lines.append("")

        if not scenario.users:
            failed += 1
            lines.append("- Status: FAILED")
            lines.append("- Reason: No user prompt found in scenario block.")
            lines.append("")
            REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
            continue

        session_id = f"scenario-{scenario.scenario_id.replace('.', '-')}-{idx:03d}"
        lines.append(f"- Session: {session_id}")
        lines.append(f"- User turns: {len(scenario.users)}")
        lines.append(f"- Expected: {scenario.expected or '(not specified)'}")
        lines.append("")

        turn_results: list[dict[str, Any]] = []
        errors: list[str] = []

        for turn_idx, msg in enumerate(scenario.users, start=1):
            lines.append(f"### Turn {turn_idx}")
            lines.append(f"- User: {msg}")
            try:
                result = await asyncio.wait_for(run_turn(msg, session_id=session_id), timeout=180)
                turn_results.append(result)
                lines.append(f"- Model: {result.get('model')}")
                lines.append(f"- Intent: {result.get('intent')}")
                lines.append(f"- Surface: {result.get('action_surface')}")
                lines.append(f"- Action: {result.get('action')}")
                lines.append(f"- Pending: {bool(result.get('pending_action'))}")
                lines.append(f"- Response: {trim_text(str(result.get('content') or ''), 600)}")
            except Exception as exc:
                err = f"Turn {turn_idx} exception: {type(exc).__name__}: {exc}"
                errors.append(err)
                lines.append(f"- ERROR: {err}")
                lines.append("- Trace:")
                lines.append("```")
                lines.append(trim_text(traceback.format_exc(), 2000))
                lines.append("```")
                break
            lines.append("")

        analysis_issues: list[str] = []
        if turn_results:
            analysis_issues.extend(analyze_expectation(scenario.expected, turn_results[-1]))

        if errors or analysis_issues:
            failed += 1
            lines.append("### Analysis")
            lines.append("- Status: FAILED")
            for err in errors:
                lines.append(f"- Runtime error: {err}")
            for issue in analysis_issues:
                lines.append(f"- Behavior issue: {issue}")
        else:
            passed += 1
            lines.append("### Analysis")
            lines.append("- Status: PASSED")
            lines.append("- Notes: No runtime exception, response payload returned, and no heuristic mismatch detected.")

        lines.append("")
        lines.append("---")
        lines.append("")

        # Persist after every scenario as requested.
        REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    lines.append("# Summary")
    lines.append("")
    lines.append(f"- Total scenarios: {len(scenarios)}")
    lines.append(f"- Passed: {passed}")
    lines.append(f"- Failed: {failed}")
    lines.append(f"- Report: {REPORT_MD}")
    lines.append("")

    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Completed {len(scenarios)} scenarios | passed={passed} failed={failed}")
    print(f"Report written to: {REPORT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
