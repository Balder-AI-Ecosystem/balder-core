import unittest

from ecosystem.domains.desktop_control import BrowserAutomationModule


class _FakeExtensionBridge:
    def snapshot(self) -> dict:
        return {
            "updated_at": "2026-04-12T10:00:00+00:00",
            "status": "running",
            "available": True,
            "pending_commands": 2,
            "inflight_commands": 1,
            "failed_commands": 0,
        }


class _FakeDebugBridge:
    def snapshot(self) -> dict:
        return {
            "updated_at": "2026-04-12T10:00:01+00:00",
            "status": "running",
            "available": True,
            "browser_name": "coccoc",
            "port": 9222,
        }


class _FakeGuiBrokerClient:
    def snapshot(self) -> dict:
        return {
            "updated_at": "2026-04-12T10:00:02+00:00",
            "status": "running",
            "available": True,
            "requests_pending": 0,
        }


class BrowserAutomationModuleTests(unittest.TestCase):
    def test_module_manifest_is_valid(self) -> None:
        module = BrowserAutomationModule(
            extension_bridge=_FakeExtensionBridge(),
            debug_bridge=_FakeDebugBridge(),
            gui_broker_client=_FakeGuiBrokerClient(),
        )

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertEqual(manifest.module_name, "browser_automation")
        self.assertIn("browser_automation.open_url", manifest.capability_names())
        self.assertIn("browser_automation.browser_session_interact", manifest.task_types)

    def test_runtime_snapshot_aggregates_browser_and_gui_state(self) -> None:
        module = BrowserAutomationModule(
            extension_bridge=_FakeExtensionBridge(),
            debug_bridge=_FakeDebugBridge(),
            gui_broker_client=_FakeGuiBrokerClient(),
        )

        snapshot = module.runtime_snapshot()

        self.assertEqual(snapshot["status"], "available")
        self.assertTrue(snapshot["available"])
        self.assertEqual(snapshot["counters"]["extension_pending_commands"], 2)
        self.assertEqual(snapshot["browser_debug"]["browser_name"], "coccoc")
        self.assertEqual(snapshot["gui_broker"]["status"], "running")

    def test_health_snapshot_wraps_runtime_snapshot(self) -> None:
        module = BrowserAutomationModule(
            extension_bridge=_FakeExtensionBridge(),
            debug_bridge=_FakeDebugBridge(),
            gui_broker_client=_FakeGuiBrokerClient(),
        )

        health = module.health_snapshot()

        self.assertEqual(health.validate(), [])
        self.assertEqual(health.status, "available")
        self.assertTrue(health.available)
        self.assertEqual(health.counters["extension_inflight_commands"], 1)
        self.assertEqual(health.evidence["browser_extension"]["status"], "running")


if __name__ == "__main__":
    unittest.main()
