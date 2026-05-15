import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from ecosystem.skills.service_dispatch import (
    execute_service_skill,
    execute_service_skill_sync,
    execute_service_tool,
    execute_service_tool_sync,
    probe_registered_service_health,
    service_health_is_ready,
    unwrap_tool_response_output,
    unwrap_service_result_payload,
)


class SkillServiceDispatchTests(unittest.IsolatedAsyncioTestCase):
    def test_service_health_is_ready_matches_expected_statuses(self) -> None:
        self.assertTrue(service_health_is_ready({"status": "available", "available": True}))
        self.assertTrue(service_health_is_ready({"status": "degraded", "available": True}))
        self.assertFalse(service_health_is_ready({"status": "blocked", "available": False}))

    def test_unwrap_service_result_payload_prefers_artifacts_result(self) -> None:
        payload = unwrap_service_result_payload(
            {
                "status": "completed",
                "artifacts": {"result": {"status": "completed", "detail": "ok"}},
            }
        )

        self.assertEqual(payload, {"status": "completed", "detail": "ok"})

    def test_unwrap_tool_response_output_prefers_canonical_output(self) -> None:
        payload = unwrap_tool_response_output(
            {
                "ok": True,
                "tool": "lab.runtime_snapshot",
                "output": {"status": "available", "available": True},
                "error": None,
                "meta": {"status": "completed"},
            }
        )

        self.assertEqual(payload, {"status": "available", "available": True})

    async def test_execute_service_skill_uses_resolved_client(self) -> None:
        fake_client = SimpleNamespace(
            healthcheck=AsyncMock(return_value={"status": "available", "available": True}),
            execute_tool=AsyncMock(
                return_value={
                    "ok": True,
                    "tool": "lab.execute_tool_action",
                    "output": {"status": "completed", "detail": "ok"},
                    "error": None,
                    "meta": {"status": "completed"},
                }
            ),
        )

        with patch(
            "ecosystem.skills.service_dispatch.resolve_service_skill_client",
            return_value=fake_client,
        ):
            payload = await execute_service_skill(
                capability="lab.execute_tool_action",
                parameters={"adapter_name": "web_browser", "action": "fetch"},
                task_id="lab-service-1",
            )

        self.assertEqual(payload, {"status": "completed", "detail": "ok"})

    async def test_execute_service_tool_returns_canonical_payload(self) -> None:
        fake_client = SimpleNamespace(
            healthcheck=AsyncMock(return_value={"status": "available", "available": True}),
            execute_tool=AsyncMock(
                return_value={
                    "ok": True,
                    "tool": "lab.runtime_snapshot",
                    "output": {"status": "available", "available": True},
                    "error": None,
                    "meta": {"status": "completed"},
                }
            ),
        )

        with patch(
            "ecosystem.skills.service_dispatch.resolve_service_skill_client",
            return_value=fake_client,
        ):
            payload = await execute_service_tool(
                tool="lab.runtime_snapshot",
                input={},
                context={"task_id": "lab-service-3", "session_id": "operator-a"},
            )

        self.assertEqual(
            payload,
            {
                "ok": True,
                "tool": "lab.runtime_snapshot",
                "output": {"status": "available", "available": True},
                "error": None,
                "meta": {"status": "completed"},
            },
        )

    def test_execute_service_skill_sync_uses_resolved_client(self) -> None:
        fake_client = SimpleNamespace(
            healthcheck_sync=lambda timeout_seconds=None: {"status": "available", "available": True},
            execute_tool_sync=lambda **kwargs: {
                "ok": True,
                "tool": "lab.runtime_snapshot",
                "output": {"status": "completed", "detail": "ok"},
                "error": None,
                "meta": {"status": "completed"},
            },
        )

        with patch(
            "ecosystem.skills.service_dispatch.resolve_service_skill_client",
            return_value=fake_client,
        ):
            payload = execute_service_skill_sync(
                capability="lab.runtime_snapshot",
                parameters={},
                task_id="lab-service-2",
            )

        self.assertEqual(payload, {"status": "completed", "detail": "ok"})

    def test_execute_service_tool_sync_returns_canonical_payload(self) -> None:
        fake_client = SimpleNamespace(
            healthcheck_sync=lambda timeout_seconds=None: {"status": "available", "available": True},
            execute_tool_sync=lambda **kwargs: {
                "ok": True,
                "tool": "lab.runtime_snapshot",
                "output": {"status": "available", "available": True},
                "error": None,
                "meta": {"status": "completed"},
            },
        )

        with patch(
            "ecosystem.skills.service_dispatch.resolve_service_skill_client",
            return_value=fake_client,
        ):
            payload = execute_service_tool_sync(
                tool="lab.runtime_snapshot",
                input={},
                context={"task_id": "lab-service-4", "session_id": "operator-a"},
            )

        self.assertEqual(
            payload,
            {
                "ok": True,
                "tool": "lab.runtime_snapshot",
                "output": {"status": "available", "available": True},
                "error": None,
                "meta": {"status": "completed"},
            },
        )

    def test_probe_registered_service_health_returns_blocked_payload_on_exception(self) -> None:
        registered = SimpleNamespace()

        with patch(
            "ecosystem.skills.service_dispatch.load_service_skill_client",
            side_effect=RuntimeError("service offline"),
        ):
            payload = probe_registered_service_health(registered)

        self.assertEqual(payload["status"], "blocked")
        self.assertFalse(payload["available"])


if __name__ == "__main__":
    unittest.main()