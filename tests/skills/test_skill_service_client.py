import unittest
from unittest.mock import AsyncMock, Mock, patch

from ecosystem.skills import SkillRepoRegistry, load_service_skill_client
from ecosystem.skills.service_client import build_service_compatibility_execute_body, normalize_service_tool_response


class SkillServiceClientTests(unittest.IsolatedAsyncioTestCase):
    def test_build_service_compatibility_execute_body_maps_tool_contract(self) -> None:
        body = build_service_compatibility_execute_body(
            tool="lab.runtime_snapshot",
            input={"state_dir": "D:/tmp"},
            context={"task_id": "lab-service-ctx-1", "session_id": "operator-a", "trace_id": "trace-1"},
        )

        self.assertEqual(
            body,
            {
                "capability": "lab.runtime_snapshot",
                "parameters": {"state_dir": "D:/tmp"},
                "task_id": "lab-service-ctx-1",
                "session_id": "operator-a",
            },
        )

    def test_normalize_service_tool_response_maps_task_style_payload(self) -> None:
        payload = normalize_service_tool_response(
            {
                "task_id": "lab-service-ctx-2",
                "status": "completed",
                "detail": "ok",
                "capability": "lab.runtime_snapshot",
                "module_name": "skill-lab",
                "artifacts": {"result": {"status": "available", "available": True}},
                "next_actions": [],
            },
            tool="lab.runtime_snapshot",
        )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["tool"], "lab.runtime_snapshot")
        self.assertEqual(payload["output"], {"status": "available", "available": True})

    async def test_load_service_skill_client_from_registry_and_execute(self) -> None:
        registry = SkillRepoRegistry(probe_service_health=False)
        registered = registry.resolve_capability("lab.execute_tool_action")

        self.assertIsNotNone(registered)
        assert registered is not None

        response = Mock()
        response.json.return_value = {
            "task_id": "lab-service-1",
            "status": "completed",
            "detail": "ok",
            "capability": "lab.execute_tool_action",
            "artifacts": {"result": {"status": "completed", "detail": "ok"}},
        }
        response.raise_for_status.return_value = None

        client_cm = AsyncMock()
        client_cm.__aenter__.return_value.post = AsyncMock(return_value=response)

        with patch("ecosystem.skills.service_client.httpx.AsyncClient", return_value=client_cm):
            client = load_service_skill_client(registered)
            payload = await client.execute(
                capability="lab.execute_tool_action",
                parameters={"adapter_name": "web_browser", "action": "fetch"},
                task_id="lab-service-1",
            )

        self.assertEqual(client.base_url, "http://127.0.0.1:8410")
        self.assertEqual(client.execute_url, "http://127.0.0.1:8410/execute")
        self.assertEqual(payload["status"], "completed")

    async def test_load_service_skill_client_execute_tool_uses_canonical_contract(self) -> None:
        registry = SkillRepoRegistry(probe_service_health=False)
        registered = registry.resolve_capability("lab.runtime_snapshot")

        self.assertIsNotNone(registered)
        assert registered is not None

        response = Mock()
        response.json.return_value = {
            "task_id": "lab-service-1",
            "status": "completed",
            "detail": "ok",
            "capability": "lab.runtime_snapshot",
            "module_name": "skill-lab",
            "artifacts": {"result": {"status": "available", "available": True}},
        }
        response.raise_for_status.return_value = None

        post = AsyncMock(return_value=response)
        client_cm = AsyncMock()
        client_cm.__aenter__.return_value.post = post

        with patch("ecosystem.skills.service_client.httpx.AsyncClient", return_value=client_cm):
            client = load_service_skill_client(registered)
            payload = await client.execute_tool(
                tool="lab.runtime_snapshot",
                input={"state_dir": "D:/tmp"},
                context={"task_id": "lab-service-1", "session_id": "operator-a", "trace_id": "trace-1"},
            )

        self.assertTrue(payload["ok"])
        self.assertEqual(payload["tool"], "lab.runtime_snapshot")
        self.assertEqual(payload["output"], {"status": "available", "available": True})
        post.assert_awaited_once_with(
            client.execute_url,
            json={
                "capability": "lab.runtime_snapshot",
                "parameters": {"state_dir": "D:/tmp"},
                "task_id": "lab-service-1",
                "session_id": "operator-a",
            },
        )

    def test_service_skill_client_sync_healthcheck_and_execute(self) -> None:
        registry = SkillRepoRegistry(probe_service_health=False)
        registered = registry.resolve_capability("lab.health_snapshot")

        self.assertIsNotNone(registered)
        assert registered is not None

        health_response = Mock()
        health_response.json.return_value = {
            "status": "available",
            "available": True,
            "detail": "service ready",
        }
        health_response.raise_for_status.return_value = None

        execute_response = Mock()
        execute_response.json.return_value = {
            "task_id": "lab-service-2",
            "status": "completed",
            "detail": "ok",
            "capability": "lab.runtime_snapshot",
            "artifacts": {"result": {"status": "available", "available": True}},
        }
        execute_response.raise_for_status.return_value = None

        client_cm = Mock()
        client_cm.__enter__ = Mock(return_value=client_cm)
        client_cm.__exit__ = Mock(return_value=None)
        client_cm.get = Mock(return_value=health_response)
        client_cm.post = Mock(return_value=execute_response)

        with patch("ecosystem.skills.service_client.httpx.Client", return_value=client_cm):
            client = load_service_skill_client(registered)
            health_payload = client.healthcheck_sync()
            execute_payload = client.execute_sync(
                capability="lab.runtime_snapshot",
                parameters={},
                task_id="lab-service-2",
            )

        self.assertEqual(client.health_url, "http://127.0.0.1:8410/health")
        self.assertEqual(health_payload["status"], "available")
        self.assertEqual(execute_payload["status"], "completed")

    async def test_load_voice_service_skill_client_from_registry(self) -> None:
        registry = SkillRepoRegistry(probe_service_health=False)
        registered = registry.resolve_capability("voice_pipeline.runtime_snapshot")

        self.assertIsNotNone(registered)
        assert registered is not None

        response = Mock()
        response.json.return_value = {
            "task_id": "voice-service-1",
            "status": "completed",
            "detail": "ok",
            "capability": "voice_pipeline.runtime_snapshot",
            "artifacts": {"result": {"status": "ready", "available": True}},
        }
        response.raise_for_status.return_value = None

        client_cm = AsyncMock()
        client_cm.__aenter__.return_value.post = AsyncMock(return_value=response)

        with patch("ecosystem.skills.service_client.httpx.AsyncClient", return_value=client_cm):
            client = load_service_skill_client(registered)
            payload = await client.execute(
                capability="voice_pipeline.runtime_snapshot",
                parameters={},
                task_id="voice-service-1",
            )

        self.assertEqual(client.base_url, "http://127.0.0.1:8420")
        self.assertEqual(client.execute_url, "http://127.0.0.1:8420/execute")
        self.assertEqual(payload["status"], "completed")


if __name__ == "__main__":
    unittest.main()