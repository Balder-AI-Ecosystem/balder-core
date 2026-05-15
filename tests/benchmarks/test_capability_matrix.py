import unittest
import uuid
from unittest.mock import Mock, patch

from ecosystem.config import get_settings
from ecosystem.evaluation_layer.benchmarks import CapabilityMatrixRunner, CapabilitySuite


class CapabilityMatrixTests(unittest.TestCase):
    @patch("ecosystem.evaluation_layer.benchmarks.capability_matrix.subprocess.run")
    def test_capability_matrix_writes_latest_state(self, mock_run) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"capability_matrix_state_{uuid.uuid4().hex}"
        outputs_dir = settings.tmp_dir / f"capability_matrix_output_{uuid.uuid4().hex}"
        suites = (
            CapabilitySuite("suite_one", "capability", "Suite One", ("tests.test_smoke",)),
            CapabilitySuite("suite_two", "safety", "Suite Two", ("tests.test_safe_self_upgrade",)),
        )
        mock_run.side_effect = [
            Mock(returncode=0, stdout="ok", stderr=""),
            Mock(returncode=1, stdout="failed", stderr="AssertionError"),
        ]

        result = CapabilityMatrixRunner(state_dir=state_dir, outputs_dir=outputs_dir).run(suites)

        self.assertEqual(result["overall_status"], "degraded")
        self.assertEqual(result["passed_suites"], 1)
        self.assertEqual(result["total_suites"], 2)
        self.assertEqual(len(result["suites"]), 2)
        self.assertTrue((state_dir / "latest_capability_matrix.json").exists())


if __name__ == "__main__":
    unittest.main()
