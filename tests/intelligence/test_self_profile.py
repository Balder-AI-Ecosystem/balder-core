import json
import unittest
import uuid

from ecosystem.config import get_settings
from ecosystem.intelligence.self_model import SelfModelIndexer, SelfProfileBuilder


class SelfProfileTests(unittest.TestCase):
    def test_profile_builder_writes_grounded_self_profile(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"self_profile_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        SelfModelIndexer(root_dir=settings.root_dir, state_dir=state_dir).write()

        profile, path = SelfProfileBuilder(root_dir=settings.root_dir, state_dir=state_dir).write()

        self.assertTrue(path.endswith("self_profile.json"))
        self.assertIn("local_autonomous_ai_runtime", profile.identity)
        self.assertIn("/chat", profile.runtime_surfaces)
        self.assertIn("local_first_retrieval", profile.core_capabilities)
        self.assertIn("docs/ARCHITECTURE.md", profile.key_artifacts)

        payload = json.loads((state_dir / "self_profile.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["identity"], profile.identity)
        self.assertIn("dashboard_and_http_chat_surface", payload["core_capabilities"])

    def test_profile_builder_renders_self_understanding_context(self) -> None:
        settings = get_settings()
        state_dir = settings.tmp_dir / f"self_profile_context_{uuid.uuid4().hex}"
        state_dir.mkdir(parents=True, exist_ok=True)
        SelfModelIndexer(root_dir=settings.root_dir, state_dir=state_dir).write()

        context = SelfProfileBuilder(root_dir=settings.root_dir, state_dir=state_dir).render_context()

        self.assertIn("[SELF_UNDERSTANDING_CONTEXT]", context)
        self.assertIn("identity=", context)
        self.assertIn("core_capabilities=", context)


if __name__ == "__main__":
    unittest.main()
