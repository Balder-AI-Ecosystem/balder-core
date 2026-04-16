import shutil
import unittest
import uuid
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.runtime.windows_startup import WindowsStartupLauncherManager


class WindowsStartupLauncherTests(unittest.TestCase):
    def test_install_runtime_launcher_writes_cmd_file(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"startup_launcher_{uuid.uuid4().hex}"
        startup_dir = root / "startup"
        state_dir = root / "state"
        try:
            manager = WindowsStartupLauncherManager(startup_dir=startup_dir, state_dir=state_dir)
            payload = manager.install_runtime_launcher(name="JARVIS Runtime Stack", public=True)

            launcher_path = Path(payload["path"])
            content = launcher_path.read_text(encoding="utf-8")
            self.assertTrue(launcher_path.exists())
            self.assertIn("run_runtime_service.ps1", content)
            self.assertIn("-Public", content)
            self.assertIn("start \"\" powershell.exe", content)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_install_recovery_launcher_writes_cmd_file(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"startup_launcher_{uuid.uuid4().hex}"
        startup_dir = root / "startup"
        state_dir = root / "state"
        try:
            manager = WindowsStartupLauncherManager(startup_dir=startup_dir, state_dir=state_dir)
            payload = manager.install_recovery_launcher(name="JARVIS Runtime Recovery")

            launcher_path = Path(payload["path"])
            content = launcher_path.read_text(encoding="utf-8")
            self.assertTrue(launcher_path.exists())
            self.assertIn("runtime_recovery_check.ps1", content)
            self.assertIn("-StartIfNeeded", content)
            self.assertIn("startup_recovery", content)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_remove_launcher_deletes_cmd_file(self) -> None:
        settings = get_settings()
        root = settings.tmp_dir / f"startup_launcher_{uuid.uuid4().hex}"
        startup_dir = root / "startup"
        state_dir = root / "state"
        try:
            manager = WindowsStartupLauncherManager(startup_dir=startup_dir, state_dir=state_dir)
            installed = manager.install_runtime_launcher(name="JARVIS Runtime Stack")
            launcher_path = Path(installed["path"])

            payload = manager.remove_launcher(name="JARVIS Runtime Stack")

            self.assertFalse(payload["active"])
            self.assertIn(payload["launcher_state"], {"missing", "disabled"})
            self.assertIn(payload["removal_mode"], {"deleted", "disabled_stub"})
            if launcher_path.exists():
                content = launcher_path.read_text(encoding="utf-8")
                self.assertIn(manager.DISABLED_MARKER, content)
                self.assertEqual(payload["launcher_state"], "disabled")
                self.assertEqual(payload["removal_mode"], "disabled_stub")
            else:
                self.assertFalse(payload["exists"])
                self.assertEqual(payload["launcher_state"], "missing")
                self.assertEqual(payload["removal_mode"], "deleted")
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
