from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATASET = "terminal-bench-core==0.1.1"


def _terminal_bench_cli() -> str:
    direct = shutil.which("tb") or shutil.which("terminal-bench")
    if direct:
        return direct
    scripts_dir = Path(sys.executable).resolve().parent
    for name in ("tb.exe", "terminal-bench.exe", "tb", "terminal-bench"):
        candidate = scripts_dir / name
        if candidate.exists():
            return str(candidate)
    return "tb"


def build_terminal_bench_command(
    *,
    dataset: str,
    task_id: str | list[str] | None,
    agent_import_path: str,
    extra_args: list[str] | None = None,
) -> list[str]:
    tb = _terminal_bench_cli()
    command = [
        tb,
        "run",
        "--dataset",
        dataset,
        "--agent-import-path",
        agent_import_path,
    ]
    for item in _normalize_task_ids(task_id):
        command.extend(["--task-id", item])
    if extra_args:
        command.extend(extra_args)
    return command


def _normalize_task_ids(task_id: str | list[str] | None) -> list[str]:
    if task_id is None:
        return []
    if isinstance(task_id, str):
        return [task_id] if task_id.strip() else []
    return [str(item).strip() for item in task_id if str(item).strip()]


def _extra_arg_value(args: list[str] | None, option: str) -> str | None:
    if not args:
        return None
    for index, item in enumerate(args):
        if item == option and index + 1 < len(args):
            return args[index + 1]
        prefix = option + "="
        if item.startswith(prefix):
            return item[len(prefix) :]
    return None


def _safe_run_id(run_id: str) -> str:
    normalized = re.sub(r"[^a-z0-9_-]+", "-", str(run_id or "").lower()).strip("-_")
    return normalized or "jarvis-terminal-run"


def _sanitize_extra_args(extra_args: list[str] | None) -> list[str]:
    if not extra_args:
        return []
    sanitized = list(extra_args)
    index = 0
    while index < len(sanitized):
        item = sanitized[index]
        if item == "--run-id" and index + 1 < len(sanitized):
            sanitized[index + 1] = _safe_run_id(sanitized[index + 1])
            index += 2
            continue
        if item.startswith("--run-id="):
            sanitized[index] = "--run-id=" + _safe_run_id(item.split("=", 1)[1])
        index += 1
    return sanitized


def _load_official_results(extra_args: list[str] | None) -> dict[str, Any] | None:
    run_id = _extra_arg_value(extra_args, "--run-id")
    if not run_id:
        return None
    output_path = _extra_arg_value(extra_args, "--output-path") or "runs"
    results_path = (ROOT / output_path / run_id / "results.json").resolve()
    if not results_path.exists():
        return {"results_path": str(results_path), "present": False}
    try:
        data = json.loads(results_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"results_path": str(results_path), "present": True, "error": f"{exc.__class__.__name__}: {exc}"}
    return {
        "results_path": str(results_path),
        "present": True,
        "n_resolved": data.get("n_resolved"),
        "n_unresolved": data.get("n_unresolved"),
        "accuracy": data.get("accuracy"),
        "resolved_ids": data.get("resolved_ids"),
        "unresolved_ids": data.get("unresolved_ids"),
        "raw": data,
    }


def _content_done(content: str) -> bool:
    lowered = str(content or "").strip().lower()
    return lowered in {"done", "final", "task complete", "complete", "finished"} or lowered.startswith("done:")


def _summarize_agent_log_dir(run_dir: Path) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "run_dir": str(run_dir),
        "present": run_dir.exists(),
        "log_files": 0,
        "total_steps": 0,
        "commands_extracted": 0,
        "empty_command_steps": 0,
        "command_parse_errors": 0,
        "repeated_command_steps": 0,
        "turn_errors": 0,
        "command_parse_error_rate": 0.0,
        "repeated_command_rate": 0.0,
        "models": [],
        "self_query_types": {},
        "tasks": {},
    }
    if not run_dir.exists():
        return summary

    models: set[str] = set()
    self_query_types: dict[str, int] = {}
    tasks: dict[str, dict[str, Any]] = {}
    for log_path in run_dir.rglob("jarvis_terminal_bench_agent.jsonl"):
        summary["log_files"] += 1
        relative_parts = log_path.relative_to(run_dir).parts
        task_id = relative_parts[0] if relative_parts else log_path.parent.name
        task_summary = tasks.setdefault(
            task_id,
            {
                "steps": 0,
                "commands_extracted": 0,
                "command_parse_errors": 0,
                "repeated_command_steps": 0,
                "turn_errors": 0,
            },
        )
        previous_command = None
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                summary["command_parse_errors"] += 1
                task_summary["command_parse_errors"] += 1
                continue
            content = str(row.get("content") or "")
            command = str(row.get("command") or "").strip()
            error = row.get("error")
            model = row.get("jarvis_model")
            self_query_type = row.get("self_query_type")

            summary["total_steps"] += 1
            task_summary["steps"] += 1
            if model:
                models.add(str(model))
            if self_query_type:
                key = str(self_query_type)
                self_query_types[key] = self_query_types.get(key, 0) + 1
            if error:
                summary["turn_errors"] += 1
                task_summary["turn_errors"] += 1
            if command:
                summary["commands_extracted"] += 1
                task_summary["commands_extracted"] += 1
                if previous_command == command:
                    summary["repeated_command_steps"] += 1
                    task_summary["repeated_command_steps"] += 1
                previous_command = command
            else:
                summary["empty_command_steps"] += 1
                if content.strip() and not _content_done(content):
                    summary["command_parse_errors"] += 1
                    task_summary["command_parse_errors"] += 1

    total_steps = max(1, int(summary["total_steps"]))
    commands = max(1, int(summary["commands_extracted"]))
    summary["command_parse_error_rate"] = round(float(summary["command_parse_errors"]) / total_steps, 4)
    summary["repeated_command_rate"] = round(float(summary["repeated_command_steps"]) / commands, 4)
    summary["models"] = sorted(models)
    summary["self_query_types"] = dict(sorted(self_query_types.items()))
    summary["tasks"] = dict(sorted(tasks.items()))
    return summary


def _load_agent_log_summary(extra_args: list[str] | None) -> dict[str, Any] | None:
    run_id = _extra_arg_value(extra_args, "--run-id")
    if not run_id:
        return None
    output_path = _extra_arg_value(extra_args, "--output-path") or "runs"
    return _summarize_agent_log_dir((ROOT / output_path / run_id).resolve())


def _windows_unix_tools_path() -> str | None:
    candidates = [
        Path("C:/Program Files/Git/usr/bin"),
        Path("C:/Program Files (x86)/Git/usr/bin"),
    ]
    for candidate in candidates:
        if (candidate / "rm.exe").exists():
            return str(candidate)
    return None


def _env_with_unix_tools() -> dict[str, str]:
    env = os.environ.copy()
    python_paths = [
        str(ROOT / "lab" / "benchmarks" / "terminal_bench_windows_patch"),
        str(ROOT),
    ]
    existing_pythonpath = env.get("PYTHONPATH", "")
    if existing_pythonpath:
        python_paths.append(existing_pythonpath)
    env["PYTHONPATH"] = os.pathsep.join(python_paths)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    tools_path = _windows_unix_tools_path()
    if tools_path:
        env["PATH"] = tools_path + os.pathsep + env.get("PATH", "")
    return env


def _run_command(command: list[str], *, timeout: int = 60, env: dict[str, str] | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=env,
        )
        return {
            "command": command,
            "return_code": completed.returncode,
            "duration_seconds": round(time.perf_counter() - started, 3),
            "stdout": completed.stdout.strip()[-4000:],
            "stderr": completed.stderr.strip()[-4000:],
        }
    except Exception as exc:
        return {
            "command": command,
            "return_code": 1,
            "duration_seconds": round(time.perf_counter() - started, 3),
            "stdout": "",
            "stderr": f"{exc.__class__.__name__}: {exc}",
        }


def _render_report(payload: dict[str, Any]) -> str:
    lines = [
        "# Terminal-Bench Official Harness Run",
        "",
        f"- Updated at: `{payload['updated_at']}`",
        f"- Status: `{payload['status']}`",
        f"- Dataset: `{payload['dataset']}`",
        f"- Task ID: `{payload.get('task_id') or 'all/default'}`",
        f"- Agent import path: `{payload['agent_import_path']}`",
        f"- terminal_bench package installed: `{payload['preflight']['terminal_bench_package_installed']}`",
        f"- CLI present: `{payload['preflight']['cli_present']}`",
        f"- Docker OK: `{payload['preflight']['docker_ok']}`",
        "",
        "## Command",
        "",
        "```powershell",
        " ".join(payload["terminal_bench_command"]),
        "```",
        "",
    ]
    if payload.get("blocked_reasons"):
        lines.extend(["## Blocked Reasons", ""])
        for reason in payload["blocked_reasons"]:
            lines.append(f"- {reason}")
        lines.append("")
    if payload.get("run_result"):
        lines.extend(
            [
                "## Run Result",
                "",
                f"- Return code: `{payload['run_result'].get('return_code')}`",
                f"- Duration: `{payload['run_result'].get('duration_seconds')}` seconds",
                "",
            ]
        )
    if payload.get("official_results"):
        official = payload["official_results"]
        lines.extend(["## Official Results", ""])
        lines.extend(
            [
                f"- Results path: `{official.get('results_path')}`",
                f"- Present: `{official.get('present')}`",
                f"- Resolved: `{official.get('n_resolved')}`",
                f"- Unresolved: `{official.get('n_unresolved')}`",
                f"- Accuracy: `{official.get('accuracy')}`",
                "",
            ]
        )
    if payload.get("agent_log_summary"):
        logs = payload["agent_log_summary"]
        lines.extend(["## Agent Log Summary", ""])
        lines.extend(
            [
                f"- Run dir: `{logs.get('run_dir')}`",
                f"- Log files: `{logs.get('log_files')}`",
                f"- Total steps: `{logs.get('total_steps')}`",
                f"- Commands extracted: `{logs.get('commands_extracted')}`",
                f"- Command parse errors: `{logs.get('command_parse_errors')}`",
                f"- Command parse error rate: `{logs.get('command_parse_error_rate')}`",
                f"- Repeated command steps: `{logs.get('repeated_command_steps')}`",
                f"- Repeated command rate: `{logs.get('repeated_command_rate')}`",
                f"- Models: `{logs.get('models')}`",
                "",
            ]
        )
    return "\n".join(lines)


def run(
    *,
    dataset: str,
    task_id: str | list[str] | None,
    agent_import_path: str,
    execute: bool,
    timeout: int,
    extra_args: list[str] | None = None,
) -> dict[str, Any]:
    docker_probe = _run_command(["docker", "version", "--format", "{{.Server.Version}}"], timeout=30)
    tb_path = _terminal_bench_cli()
    cli_present = tb_path != "tb" or bool(shutil.which("tb"))
    preflight = {
        "terminal_bench_package_installed": importlib.util.find_spec("terminal_bench") is not None,
        "cli_present": cli_present,
        "cli_path": tb_path,
        "docker_ok": docker_probe.get("return_code") == 0,
        "docker_probe": docker_probe,
        "adapter_present": (ROOT / "lab" / "benchmarks" / "terminal_bench_jarvis_agent.py").exists(),
        "windows_unix_tools_path": _windows_unix_tools_path(),
    }
    command = build_terminal_bench_command(
        dataset=dataset,
        task_id=task_id,
        agent_import_path=agent_import_path,
        extra_args=_sanitize_extra_args(extra_args),
    )
    blocked_reasons = []
    if not preflight["terminal_bench_package_installed"]:
        blocked_reasons.append("Python package `terminal_bench` is not installed in the current environment.")
    if not preflight["cli_present"]:
        blocked_reasons.append("Terminal-Bench CLI `tb`/`terminal-bench` was not found on PATH.")
    if not preflight["docker_ok"]:
        blocked_reasons.append("Docker is not reachable from this environment.")
    if not preflight["adapter_present"]:
        blocked_reasons.append("JARVIS Terminal-Bench adapter file is missing.")
    if not execute:
        blocked_reasons.append("Official Terminal-Bench run was not executed because `--execute` was not set.")

    run_result = None
    if execute and not blocked_reasons:
        run_result = _run_command(command, timeout=timeout, env=_env_with_unix_tools())
    sanitized_extra_args = _sanitize_extra_args(extra_args)
    official_results = _load_official_results(sanitized_extra_args) if run_result else None
    agent_log_summary = _load_agent_log_summary(sanitized_extra_args) if run_result else None

    status = "executed" if run_result else "blocked" if blocked_reasons else "ready"
    if run_result and run_result.get("return_code") != 0:
        status = "failed"
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "dataset": dataset,
        "task_id": task_id,
        "agent_import_path": agent_import_path,
        "preflight": preflight,
        "terminal_bench_command": command,
        "blocked_reasons": blocked_reasons,
        "run_result": run_result,
        "official_results": official_results,
        "agent_log_summary": agent_log_summary,
    }
    outputs_dir = ROOT / "runtime" / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    artifact_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = outputs_dir / f"terminal_bench_official_harness_{artifact_id}.json"
    report_path = outputs_dir / f"terminal_bench_official_harness_{artifact_id}.md"
    payload["json_path"] = str(json_path)
    payload["report_path"] = str(report_path)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(_render_report(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run or preflight the official Terminal-Bench harness.")
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--task-id", action="append")
    parser.add_argument(
        "--agent-import-path",
        default="lab.benchmarks.terminal_bench_jarvis_agent:JarvisTerminalBenchAgent",
    )
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--timeout", type=int, default=3600)
    args, passthrough_args = parser.parse_known_args()
    payload = run(
        dataset=args.dataset,
        task_id=args.task_id or ["hello-world"],
        agent_import_path=args.agent_import_path,
        execute=args.execute,
        timeout=max(60, args.timeout),
        extra_args=passthrough_args,
    )
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0 if payload["status"] in {"ready", "executed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
