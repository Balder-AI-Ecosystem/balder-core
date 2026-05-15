import json
import os
import tempfile
import unittest
from pathlib import Path

from ecosystem.skills import run_skill_repo_script_main


def _write_manifest(path: Path, *, name: str) -> None:
    path.write_text(
        "\n".join(
            [
                f"name: {name}",
                "version: 0.1.0",
                "mode: service",
                "entrypoint: src.app:app",
                'core_api: ">=1.0,<2.0"',
                "capabilities:",
                "  - id: test.capability",
                "    description: test",
                "    input_schema:",
                "      type: object",
                "    output_schema:",
                "      type: object",
                "    risk_level: low",
                "    confirmation_required: false",
                "    retry_policy: none",
                "    observability_events:",
                "      - test.event",
                "healthcheck:",
                "  kind: http",
                "  url: http://127.0.0.1:1/health",
                "service:",
                "  base_url: http://127.0.0.1:1",
                "  execute_path: /execute",
                "  health_path: /health",
                "timeout_ms: 1000",
            ]
        ),
        encoding="utf-8",
    )


def _write_registry(path: Path, *, repo_name: str, repo_path: Path, manifest_path: Path) -> None:
    path.write_text(
        "\n".join(
            [
                "skills:",
                f"  - name: {repo_name}",
                f"    path: {repo_path}",
                "    mode: service",
                "    enabled: true",
                f"    manifest: {manifest_path}",
                '    core_api: ">=1.0,<2.0"',
            ]
        ),
        encoding="utf-8",
    )


class SkillRepoLauncherTests(unittest.TestCase):
    def test_run_skill_repo_script_main_uses_registry_script_and_returns_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            repo_path = root / "skill-lab"
            script_path = repo_path / "scripts" / "probe.py"
            output_path = root / "argv.json"
            manifest_path = repo_path / "skill.yaml"
            registry_path = root / "skills_registry.yaml"
            script_path.parent.mkdir(parents=True, exist_ok=True)
            script_path.write_text(
                "import json\n"
                "import sys\n"
                "from pathlib import Path\n"
                "Path(sys.argv[1]).write_text(json.dumps({'argv': sys.argv}), encoding='utf-8')\n"
                "raise SystemExit(7)\n",
                encoding="utf-8",
            )
            _write_manifest(manifest_path, name="skill-lab")
            _write_registry(registry_path, repo_name="skill-lab", repo_path=repo_path, manifest_path=manifest_path)

            exit_code = run_skill_repo_script_main(
                "scripts/probe.py",
                registry_path=registry_path,
                env_var="",
                fallback_path=root / "missing-repo",
                argv=[str(output_path), "alpha"],
            )

            self.assertEqual(exit_code, 7)
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["argv"][1:], [str(output_path), "alpha"])
            self.assertEqual(Path(payload["argv"][0]), script_path)

    def test_run_skill_repo_script_main_prefers_env_var_over_registry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            registry_repo = root / "registry-repo"
            env_repo = root / "env-repo"
            registry_script = registry_repo / "scripts" / "probe.py"
            env_script = env_repo / "scripts" / "probe.py"
            output_path = root / "source.txt"
            registry_manifest = registry_repo / "skill.yaml"
            env_manifest = env_repo / "skill.yaml"
            registry_path = root / "skills_registry.yaml"
            registry_script.parent.mkdir(parents=True, exist_ok=True)
            env_script.parent.mkdir(parents=True, exist_ok=True)
            registry_script.write_text(
                "from pathlib import Path\n"
                "import sys\n"
                "Path(sys.argv[1]).write_text('registry', encoding='utf-8')\n"
                "raise SystemExit(2)\n",
                encoding="utf-8",
            )
            env_script.write_text(
                "from pathlib import Path\n"
                "import sys\n"
                "Path(sys.argv[1]).write_text('env', encoding='utf-8')\n"
                "raise SystemExit(5)\n",
                encoding="utf-8",
            )
            _write_manifest(registry_manifest, name="skill-lab")
            _write_manifest(env_manifest, name="skill-lab")
            _write_registry(
                registry_path,
                repo_name="skill-lab",
                repo_path=registry_repo,
                manifest_path=registry_manifest,
            )

            original = os.environ.get("JARVIS_TEST_SKILL_LAB_PATH")
            os.environ["JARVIS_TEST_SKILL_LAB_PATH"] = str(env_repo)
            try:
                exit_code = run_skill_repo_script_main(
                    "scripts/probe.py",
                    registry_path=registry_path,
                    env_var="JARVIS_TEST_SKILL_LAB_PATH",
                    argv=[str(output_path)],
                )
            finally:
                if original is None:
                    os.environ.pop("JARVIS_TEST_SKILL_LAB_PATH", None)
                else:
                    os.environ["JARVIS_TEST_SKILL_LAB_PATH"] = original

            self.assertEqual(exit_code, 5)
            self.assertEqual(output_path.read_text(encoding="utf-8"), "env")

    def test_run_skill_repo_script_main_returns_none_when_script_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            repo_path = root / "skill-lab"
            manifest_path = repo_path / "skill.yaml"
            registry_path = root / "skills_registry.yaml"
            repo_path.mkdir(parents=True, exist_ok=True)
            _write_manifest(manifest_path, name="skill-lab")
            _write_registry(registry_path, repo_name="skill-lab", repo_path=repo_path, manifest_path=manifest_path)

            exit_code = run_skill_repo_script_main(
                "scripts/missing.py",
                registry_path=registry_path,
                env_var="",
                fallback_path=root / "missing-repo",
            )

            self.assertIsNone(exit_code)


if __name__ == "__main__":
    unittest.main()