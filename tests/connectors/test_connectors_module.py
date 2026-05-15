import unittest
from types import SimpleNamespace

from ecosystem.domains.connectors import ConnectorsModule


class ConnectorsModuleTests(unittest.TestCase):
    def test_runtime_snapshot_wraps_google_workspace_snapshot(self) -> None:
        fake_manager = SimpleNamespace(
            snapshot=lambda: {
                "updated_at": "2026-04-12T00:00:00Z",
                "overall_status": "partial",
                "connector_count": 2,
                "ready_count": 1,
                "enabled_count": 1,
                "issues": ["gmail:missing_token"],
                "items": [],
            }
        )
        module = ConnectorsModule(google_workspace_manager=fake_manager)

        payload = module.runtime_snapshot()

        self.assertEqual(payload["status"], "partial")
        self.assertTrue(payload["available"])
        self.assertEqual(payload["counters"]["connector_count"], 2)
        self.assertEqual(payload["counters"]["ready_count"], 1)

    def test_module_manifest_is_valid(self) -> None:
        manifest = ConnectorsModule(
            google_workspace_manager=SimpleNamespace(snapshot=lambda: {"overall_status": "missing"})
        ).module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "connectors")

    def test_health_snapshot_wraps_runtime_snapshot(self) -> None:
        fake_manager = SimpleNamespace(
            snapshot=lambda: {
                "updated_at": "2026-04-12T00:00:00Z",
                "overall_status": "ready",
                "connector_count": 2,
                "ready_count": 2,
                "enabled_count": 2,
                "issues": [],
                "items": [],
            }
        )
        module = ConnectorsModule(google_workspace_manager=fake_manager)

        health = module.health_snapshot()

        self.assertEqual(health.status, "ready")
        self.assertTrue(health.available)
        self.assertEqual(health.counters["ready_count"], 2)

    def test_oauth_helpers_delegate_to_google_workspace_manager(self) -> None:
        calls: list[tuple[str, dict]] = []

        def start_oauth(connector_name: str, *, redirect_uri: str | None = None):
            calls.append(("start", {"connector_name": connector_name, "redirect_uri": redirect_uri}))
            return {"status": "pending_authorization"}

        def exchange_oauth_code(
            connector_name: str,
            *,
            code: str,
            state: str,
            redirect_uri: str | None = None,
            timeout_seconds: int = 20,
        ):
            calls.append(
                (
                    "exchange",
                    {
                        "connector_name": connector_name,
                        "code": code,
                        "state": state,
                        "redirect_uri": redirect_uri,
                        "timeout_seconds": timeout_seconds,
                    },
                )
            )
            return {"status": "authorized"}

        module = ConnectorsModule(
            google_workspace_manager=SimpleNamespace(
                snapshot=lambda: {"overall_status": "missing"},
                refresh=lambda: {"overall_status": "missing"},
                start_oauth=start_oauth,
                exchange_oauth_code=exchange_oauth_code,
            )
        )

        start_payload = module.google_workspace_start_oauth("google_drive", redirect_uri="http://localhost")
        exchange_payload = module.google_workspace_exchange_oauth_code(
            "google_drive",
            code="auth-code",
            state="state-1",
            redirect_uri="http://localhost",
            timeout_seconds=30,
        )

        self.assertEqual(start_payload["status"], "pending_authorization")
        self.assertEqual(exchange_payload["status"], "authorized")
        self.assertEqual(
            calls,
            [
                ("start", {"connector_name": "google_drive", "redirect_uri": "http://localhost"}),
                (
                    "exchange",
                    {
                        "connector_name": "google_drive",
                        "code": "auth-code",
                        "state": "state-1",
                        "redirect_uri": "http://localhost",
                        "timeout_seconds": 30,
                    },
                ),
            ],
        )


if __name__ == "__main__":
    unittest.main()
