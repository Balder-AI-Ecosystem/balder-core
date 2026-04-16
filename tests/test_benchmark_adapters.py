import importlib.util
import base64
import shutil
import uuid
from pathlib import Path

from lab.benchmarks.terminal_bench_jarvis_agent import (
    JarvisTerminalBenchAgent,
    _extract_command,
    _prepare_interactive_shell_command,
    _send_terminal_command,
)
from lab.benchmarks.run_standard_benchmark_smoke import CaseResult, _run_simpleqa, _run_swe_proxy, _summarize_cases
from lab.benchmarks.run_swe_bench_official import build_swebench_evaluation_command
from lab.benchmarks.run_terminal_bench_official import (
    _env_with_unix_tools,
    _sanitize_extra_args,
    _summarize_agent_log_dir,
    build_terminal_bench_command,
)


def test_terminal_bench_adapter_extracts_fenced_command() -> None:
    content = "```bash\npwd\nls -la\n```"

    assert _extract_command(content) == "pwd\nls -la"


def test_terminal_bench_adapter_extracts_json_command() -> None:
    content = '{"command": "python -m pytest -q"}'

    assert _extract_command(content) == "python -m pytest -q"


def test_terminal_bench_adapter_extracts_fenced_json_command() -> None:
    content = '```json\n{"command":"printf \\"Hello, world!\\\\n\\" > hello.txt"}\n```'

    assert _extract_command(content) == 'printf "Hello, world!\\n" > hello.txt'


def test_terminal_bench_adapter_recovers_json_like_command_with_trailing_noise() -> None:
    content = '```json\n{"command":"python3 - <<\'PY\'\\nprint(1)\\nPY"}"}\n```'

    assert _extract_command(content) == "python3 - <<'PY'\nprint(1)\nPY"


def test_terminal_bench_adapter_rejects_natural_language_as_command() -> None:
    assert _extract_command("Chu ky tien hoa hoan tat sau 3 luot. Diem cuoi cung: 0.0") == ""
    assert _extract_command("echo hello") == "echo hello"


def test_terminal_bench_adapter_preserves_shell_command_text() -> None:
    assert _prepare_interactive_shell_command('printf "Hello, world!\\n" > hello.txt') == (
        'printf "Hello, world!\\n" > hello.txt'
    )


def test_terminal_bench_adapter_strips_harness_tmux_sentinel() -> None:
    assert _prepare_interactive_shell_command("git cherry-pick --skip && tmux wait -S done") == (
        "git cherry-pick --skip"
    )


def test_terminal_bench_adapter_wraps_multiline_commands_as_single_line_script() -> None:
    command = "python3 - <<'PY'\nprint('ok')\nPY"

    prepared = _prepare_interactive_shell_command(command)
    encoded = prepared.split("'")[3]

    assert "\n" not in prepared
    assert "base64 -d > /tmp/jarvis_terminal_bench_command.sh" in prepared
    assert base64.b64decode(encoded).decode("utf-8") == command + "\n"


def test_terminal_bench_adapter_disables_history_expansion_before_command() -> None:
    class Session:
        def __init__(self) -> None:
            self.calls = []

        def send_keys(self, keys, *, block, max_timeout_sec):
            self.calls.append((keys, block, max_timeout_sec))

    session = Session()

    _send_terminal_command(session, 'printf "Hello, world!\\n" > hello.txt', timeout_sec=20.0)

    assert session.calls[0] == (["set +H", "Enter"], True, 5.0)
    assert session.calls[1] == (['printf "Hello, world!\\n" > hello.txt', "Enter"], True, 20.0)


def test_terminal_bench_adapter_exposes_base_agent_name() -> None:
    assert JarvisTerminalBenchAgent.name() == "jarvis"


def test_standard_benchmark_summary_tracks_grounding_and_self_model_metrics() -> None:
    cases = [
        CaseResult(
            suite="SimpleQA",
            case_id="no_evidence_guess",
            metric_type="official_answer_exactish",
            status="fail",
            score=0.0,
            latency_seconds=1.0,
            prompt_sha256="p1",
            expected_sha256="e1",
            output="Paris",
            notes={"source_evidence_count": 0, "self_query_type": None},
        ),
        CaseResult(
            suite="SimpleQA",
            case_id="no_evidence_unknown",
            metric_type="official_answer_exactish",
            status="fail",
            score=0.0,
            latency_seconds=1.0,
            prompt_sha256="p2",
            expected_sha256="e2",
            output="UNKNOWN",
            notes={"source_evidence_count": 0, "self_query_type": None},
        ),
        CaseResult(
            suite="SWE-bench Verified",
            case_id="swe_1",
            metric_type="proxy_file_localization_not_official_pass_at_1",
            status="pass",
            score=1.0,
            latency_seconds=1.0,
            prompt_sha256="p3",
            expected_sha256="e3",
            output="touch file",
            notes={
                "self_query_type": "implementation_query",
                "expected_patch_files_count": 2,
                "matched_patch_files": ["a.py"],
            },
        ),
    ]

    summary = _summarize_cases(cases)

    assert summary["SimpleQA"]["unknown_rate"] == 0.5
    assert summary["SimpleQA"]["unsupported_answer_rate"] == 0.5
    assert summary["SWE-bench Verified"]["self_model_override_rate"] == 1.0
    assert summary["SWE-bench Verified"]["official_resolved_rate"] is None


def test_standard_benchmark_zero_count_suites_skip_dataset_fetch(monkeypatch) -> None:
    def fail_fetch(*args, **kwargs):
        raise AssertionError("zero-count benchmark suite should not fetch remote rows")

    monkeypatch.setattr("lab.benchmarks.run_standard_benchmark_smoke._fetch_rows", fail_fetch)

    assert _run_simpleqa(run_id="zero", count=0) == []
    assert _run_swe_proxy(run_id="zero", suite_name="SWE-bench Verified", dataset="example/dataset", count=0) == []


def test_swe_bench_official_command_includes_predictions_and_dataset() -> None:
    command = build_swebench_evaluation_command(
        dataset_name="princeton-nlp/SWE-bench_Verified",
        split="test",
        predictions_path=Path("predictions.jsonl"),
        max_workers=1,
        run_id="jarvis-test",
        cache_level="env",
        timeout=1800,
        instance_ids=["example__repo-1"],
    )

    rendered = " ".join(command)
    assert "swebench.harness.run_evaluation" in rendered
    assert "--dataset_name princeton-nlp/SWE-bench_Verified" in rendered
    assert "--predictions_path predictions.jsonl" in rendered
    assert "--instance_ids example__repo-1" in rendered


def test_terminal_bench_official_command_uses_jarvis_agent_import_path() -> None:
    command = build_terminal_bench_command(
        dataset="terminal-bench-core",
        task_id="hello-world",
        agent_import_path="lab.benchmarks.terminal_bench_jarvis_agent:JarvisTerminalBenchAgent",
        extra_args=["--n-concurrent", "1"],
    )

    rendered = " ".join(command)
    assert " run " in f" {rendered} "
    assert "--dataset terminal-bench-core" in rendered
    assert "--task-id hello-world" in rendered
    assert "JarvisTerminalBenchAgent" in rendered


def test_terminal_bench_official_command_accepts_multiple_task_ids() -> None:
    command = build_terminal_bench_command(
        dataset="terminal-bench-core==0.1.1",
        task_id=["hello-world", "fix-permissions"],
        agent_import_path="lab.benchmarks.terminal_bench_jarvis_agent:JarvisTerminalBenchAgent",
    )

    assert command.count("--task-id") == 2
    assert "hello-world" in command
    assert "fix-permissions" in command


def test_terminal_bench_runner_sets_windows_harness_env() -> None:
    env = _env_with_unix_tools()

    assert env["PYTHONIOENCODING"] == "utf-8"
    assert env["PYTHONUTF8"] == "1"
    assert "terminal_bench_windows_patch" in env["PYTHONPATH"]


def test_terminal_bench_runner_sanitizes_run_id_for_docker_compose() -> None:
    assert _sanitize_extra_args(["--run-id", "Jarvis-Terminal-20260410T1630Z"]) == [
        "--run-id",
        "jarvis-terminal-20260410t1630z",
    ]


def test_terminal_bench_runner_summarizes_agent_logs() -> None:
    run_dir = Path("runtime") / "tmp" / f"agent_log_summary_{uuid.uuid4().hex}"
    log_dir = run_dir / "hello-world" / "trial" / "agent-logs"
    try:
        log_dir.mkdir(parents=True)
        log_path = log_dir / "jarvis_terminal_bench_agent.jsonl"
        log_path.write_text(
            "\n".join(
                [
                    '{"step":1,"jarvis_model":"m","self_query_type":null,"content":"```bash\\\\nls\\\\n```","command":"ls","error":null}',
                    '{"step":2,"jarvis_model":"m","self_query_type":null,"content":"```bash\\\\nls\\\\n```","command":"ls","error":null}',
                    '{"step":3,"jarvis_model":"m","self_query_type":null,"content":"not a command","command":"","error":null}',
                ]
            ),
            encoding="utf-8",
        )

        summary = _summarize_agent_log_dir(run_dir)
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)

    assert summary["log_files"] == 1
    assert summary["total_steps"] == 3
    assert summary["commands_extracted"] == 2
    assert summary["command_parse_errors"] == 1
    assert summary["repeated_command_steps"] == 1
    assert summary["models"] == ["m"]
    assert summary["tasks"]["hello-world"]["steps"] == 3


def test_terminal_bench_windows_patch_retries_locked_recording_replace(monkeypatch) -> None:
    module_path = (
        Path(__file__).resolve().parents[1]
        / "lab"
        / "benchmarks"
        / "terminal_bench_windows_patch"
        / "sitecustomize.py"
    )
    spec = importlib.util.spec_from_file_location("terminal_bench_windows_patch_test", module_path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    class FakeTarget:
        def __init__(self) -> None:
            self.unlinked = False

        def exists(self) -> bool:
            return True

        def unlink(self) -> None:
            self.unlinked = True

    class FakeSource:
        def __init__(self) -> None:
            self.replace_calls = 0

        def replace(self, destination) -> None:
            self.replace_calls += 1
            if self.replace_calls == 1:
                raise PermissionError("simulated transient Windows lock")
            destination.replaced = True

    source = FakeSource()
    target = FakeTarget()

    monkeypatch.setattr(module.os, "name", "nt")
    monkeypatch.setattr(module.time, "sleep", lambda seconds: None)

    module._replace_path_with_windows_retry(source, target, attempts=2, delay_seconds=0.01)

    assert source.replace_calls == 2
    assert target.unlinked is True
    assert target.replaced is True
