import json
import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.domains.iot import IoTControlModule


class IoTControlModuleTests(unittest.TestCase):
    def _workspace_tmp_dir(self) -> Path:
        path = get_settings().tmp_dir / f"iot_control_test_{uuid.uuid4().hex}"
        path.mkdir(parents=True, exist_ok=True)
        self.addCleanup(lambda: shutil.rmtree(path, ignore_errors=True))
        return path

    def test_module_manifest_is_valid(self) -> None:
        root = self._workspace_tmp_dir()
        module = IoTControlModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            event_emitter=lambda kind, payload: None,
        )

        manifest = module.module_manifest()

        self.assertEqual(manifest.validate(), [])
        self.assertIn("iot.device_snapshot", manifest.capability_names())
        self.assertIn("iot.device_read", manifest.capability_names())
        self.assertIn("iot.device_actuate", manifest.capability_names())

    def test_runtime_snapshot_exposes_two_seed_devices(self) -> None:
        root = self._workspace_tmp_dir()
        module = IoTControlModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            event_emitter=lambda kind, payload: None,
        )

        payload = module.runtime_snapshot()

        self.assertEqual(payload["status"], "available")
        self.assertEqual(payload["device_count"], 2)
        self.assertEqual(payload["devices"][0]["device_id"], "plug_living_room")
        self.assertEqual(payload["devices"][1]["device_id"], "sensor_office_climate")

    def test_read_device_returns_completed_for_known_device(self) -> None:
        root = self._workspace_tmp_dir()
        module = IoTControlModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            event_emitter=lambda kind, payload: None,
        )

        payload = module.read_device("plug_living_room")

        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["device"]["state"]["power"], "off")

    def test_preview_then_confirm_actuation_updates_state(self) -> None:
        root = self._workspace_tmp_dir()
        module = IoTControlModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            event_emitter=lambda kind, payload: None,
        )

        preview = module.preview_actuation(
            device_id="plug_living_room",
            desired_state={"power": "on"},
            session_id="voice:session-1",
        )

        self.assertEqual(preview["status"], "awaiting_confirmation")
        pending_path = root / "state" / "iot_pending_actions.json"
        self.assertTrue(pending_path.exists())
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
        self.assertEqual(pending["device_id"], "plug_living_room")

        result = module.confirm_actuation(confirmation_token=preview["confirmation_token"])

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["device"]["state"]["power"], "on")
        self.assertFalse(pending_path.exists())
        records = list((root / "outputs" / "iot_actions").glob("*.json"))
        self.assertEqual(len(records), 1)

    def test_preview_blocks_read_only_device(self) -> None:
        root = self._workspace_tmp_dir()
        module = IoTControlModule(
            state_dir=root / "state",
            outputs_dir=root / "outputs",
            event_emitter=lambda kind, payload: None,
        )

        preview = module.preview_actuation(
            device_id="sensor_office_climate",
            desired_state={"temperature_c": 20},
        )

        self.assertEqual(preview["status"], "blocked")


if __name__ == "__main__":
    unittest.main()