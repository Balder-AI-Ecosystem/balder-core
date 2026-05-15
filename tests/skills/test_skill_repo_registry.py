import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ecosystem.skills import SkillCapability, SkillManifest, SkillRepoRegistry, version_in_range


class SkillRepoRegistryTests(unittest.TestCase):
    def test_version_in_range_supports_basic_semver_clauses(self) -> None:
        self.assertTrue(version_in_range("1.0.0", ">=1.0,<2.0"))
        self.assertTrue(version_in_range("1.2.3", ">=1.0,<2.0"))
        self.assertFalse(version_in_range("2.0.0", ">=1.0,<2.0"))
        self.assertFalse(version_in_range("0.9.9", ">=1.0,<2.0"))

    def test_skill_manifest_validation_detects_missing_fields(self) -> None:
        manifest = SkillManifest(
            name="",
            version="",
            mode="unknown",
            entrypoint="",
            core_api="",
            capabilities=[SkillCapability(id="", description="")],
            healthcheck={},
            timeout_ms=0,
        )

        issues = manifest.validate()

        self.assertIn("missing_name", issues)
        self.assertIn("missing_version", issues)
        self.assertIn("invalid_mode:unknown", issues)
        self.assertIn("missing_entrypoint", issues)
        self.assertIn("missing_core_api", issues)
        self.assertIn("invalid_timeout_ms", issues)
        self.assertIn("missing_healthcheck", issues)
        self.assertIn("capability:unknown:missing_id", issues)
        self.assertIn("capability:unknown:missing_description", issues)

    def test_skill_manifest_validation_detects_missing_service_fields(self) -> None:
        manifest = SkillManifest(
            name="skill-lab",
            version="1.0.0",
            mode="service",
            entrypoint="src.skill_lab_service.app:app",
            core_api=">=1.0,<2.0",
            capabilities=[
                SkillCapability(
                    id="lab.runtime_snapshot",
                    description="Return the lab runtime snapshot.",
                    input_schema={"type": "object"},
                    output_schema={"type": "object"},
                )
            ],
            healthcheck={"kind": "python"},
            timeout_ms=60000,
            service={},
        )

        issues = manifest.validate()

        self.assertIn("invalid_service_healthcheck_kind", issues)
        self.assertIn("missing_service_healthcheck_url", issues)
        self.assertIn("missing_service_base_url", issues)
        self.assertIn("missing_service_execute_path", issues)
        self.assertIn("missing_service_health_path", issues)

    def test_registry_loads_enabled_service_skill_and_preserves_service_metadata(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            skill_root = root / "skill-lab"
            skill_root.mkdir(parents=True)
            manifest_path = skill_root / "skill.yaml"
            manifest_path.write_text(
                """
name: skill-lab
version: 1.0.0
mode: service
entrypoint: src.skill_lab_service.app:app
core_api: ">=1.0,<2.0"
capabilities:
  - id: lab.runtime_snapshot
    description: Return the lab runtime snapshot.
    input_schema:
      type: object
    output_schema:
      type: object
permissions:
  file_write: true
healthcheck:
  kind: http
  url: http://127.0.0.1:8410/health
service:
  base_url: http://127.0.0.1:8410
  execute_path: /execute
  health_path: /health
timeout_ms: 120000
enabled_by_default: true
""".strip()
                + "\n",
                encoding="utf-8",
            )
            registry_path = root / "skills_registry.yaml"
            registry_path.write_text(
                f"""
skills:
  - name: skill-lab
    path: {skill_root.as_posix()}
    mode: service
    enabled: true
    manifest: {manifest_path.as_posix()}
    core_api: ">=1.0,<2.0"
""".strip()
                + "\n",
                encoding="utf-8",
            )

            with patch(
              "ecosystem.skills.service_dispatch.load_service_skill_client",
                return_value=type(
                    "_FakeClient",
                    (),
                    {
                        "healthcheck_sync": staticmethod(
                            lambda timeout_seconds=None: {
                                "status": "available",
                                "available": True,
                                "detail": "service ready",
                            }
                        )
                    },
                )(),
            ):
                registry = SkillRepoRegistry(registry_path=registry_path, core_api_version="1.0.0")

                snapshot = registry.snapshot()
                resolved = registry.resolve_capability("lab.runtime_snapshot")

                self.assertEqual(snapshot["skill_count"], 1)
                self.assertEqual(snapshot["enabled_skill_count"], 1)
                self.assertIsNotNone(resolved)
                assert resolved is not None
                self.assertEqual(resolved.mode, "service")
                self.assertEqual(resolved.manifest.service["base_url"], "http://127.0.0.1:8410")
                self.assertEqual(snapshot["items"][0]["service"]["execute_path"], "/execute")
                self.assertEqual(snapshot["items"][0]["service_health"]["status"], "available")

    def test_registry_marks_service_skill_degraded_when_health_probe_fails(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            skill_root = root / "skill-lab"
            skill_root.mkdir(parents=True)
            manifest_path = skill_root / "skill.yaml"
            manifest_path.write_text(
                """
name: skill-lab
version: 1.0.0
mode: service
entrypoint: src.skill_lab_service.app:app
core_api: ">=1.0,<2.0"
capabilities:
  - id: lab.runtime_snapshot
    description: Return the lab runtime snapshot.
    input_schema:
      type: object
    output_schema:
      type: object
healthcheck:
  kind: http
  url: http://127.0.0.1:8410/health
service:
  base_url: http://127.0.0.1:8410
  execute_path: /execute
  health_path: /health
timeout_ms: 120000
enabled_by_default: true
""".strip()
                + "\n",
                encoding="utf-8",
            )
            registry_path = root / "skills_registry.yaml"
            registry_path.write_text(
                f"""
skills:
  - name: skill-lab
    path: {skill_root.as_posix()}
    mode: service
    enabled: true
    manifest: {manifest_path.as_posix()}
    core_api: ">=1.0,<2.0"
""".strip()
                + "\n",
                encoding="utf-8",
            )

            with patch(
              "ecosystem.skills.service_dispatch.load_service_skill_client",
                side_effect=RuntimeError("service offline"),
            ):
                registry = SkillRepoRegistry(registry_path=registry_path, core_api_version="1.0.0")
                loaded = registry.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].status, "degraded")
            self.assertIn("service_unreachable", loaded[0].issues or [])
            self.assertFalse(bool((loaded[0].service_health or {}).get("available", False)))

    def test_registry_loads_enabled_skill_and_builds_capability_index(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            skill_root = root / "skill-office-mail"
            skill_root.mkdir(parents=True)
            manifest_path = skill_root / "skill.yaml"
            manifest_path.write_text(
                """
name: skill-office-mail
version: 1.0.0
mode: local_plugin
entrypoint: src.skill_office_mail.main:Skill
core_api: ">=1.0,<2.0"
capabilities:
  - id: office_mail.triage_inbox
    description: Read inbox and rank items.
    input_schema:
      type: object
    output_schema:
      type: object
permissions:
  external_actions: false
healthcheck:
  kind: python
  target: src.skill_office_mail.main:healthcheck
timeout_ms: 60000
enabled_by_default: true
""".strip()
                + "\n",
                encoding="utf-8",
            )
            registry_path = root / "skills_registry.yaml"
            registry_path.write_text(
                f"""
skills:
  - name: skill-office-mail
    path: {skill_root.as_posix()}
    mode: local_plugin
    enabled: true
    manifest: {manifest_path.as_posix()}
    core_api: ">=1.0,<2.0"
""".strip()
                + "\n",
                encoding="utf-8",
            )

            registry = SkillRepoRegistry(
              registry_path=registry_path,
              core_api_version="1.0.0",
              probe_service_health=False,
            )

            snapshot = registry.snapshot()
            resolved = registry.resolve_capability("office_mail.triage_inbox")

            self.assertEqual(snapshot["skill_count"], 1)
            self.assertEqual(snapshot["enabled_skill_count"], 1)
            self.assertEqual(snapshot["capability_count"], 1)
            self.assertEqual(registry.capability_index()["office_mail.triage_inbox"], "skill-office-mail")
            self.assertIsNotNone(resolved)
            assert resolved is not None
            self.assertEqual(resolved.name, "skill-office-mail")
            self.assertEqual(resolved.status, "enabled")

    def test_registry_blocks_incompatible_core_api(self) -> None:
        with TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            skill_root = root / "skill-office-mail"
            skill_root.mkdir(parents=True)
            manifest_path = skill_root / "skill.yaml"
            manifest_path.write_text(
                """
name: skill-office-mail
version: 1.0.0
mode: local_plugin
entrypoint: src.skill_office_mail.main:Skill
core_api: ">=2.0,<3.0"
capabilities:
  - id: office_mail.triage_inbox
    description: Read inbox and rank items.
    input_schema:
      type: object
    output_schema:
      type: object
healthcheck:
  kind: python
  target: src.skill_office_mail.main:healthcheck
timeout_ms: 60000
enabled_by_default: true
""".strip()
                + "\n",
                encoding="utf-8",
            )
            registry_path = root / "skills_registry.yaml"
            registry_path.write_text(
                f"""
skills:
  - name: skill-office-mail
    path: {skill_root.as_posix()}
    mode: local_plugin
    enabled: true
    manifest: {manifest_path.as_posix()}
    core_api: ">=2.0,<3.0"
""".strip()
                + "\n",
                encoding="utf-8",
            )

            registry = SkillRepoRegistry(
              registry_path=registry_path,
              core_api_version="1.0.0",
              probe_service_health=False,
            )

            loaded = registry.load()

            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].status, "blocked")
            self.assertIn("core_api_incompatible", loaded[0].issues or [])


if __name__ == "__main__":
    unittest.main()