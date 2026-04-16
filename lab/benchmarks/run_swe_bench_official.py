from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lab.benchmarks.swe_bench_jarvis_adapter import run as generate_predictions


def build_swebench_evaluation_command(
    *,
    dataset_name: str,
    split: str,
    predictions_path: Path,
    max_workers: int,
    run_id: str,
    cache_level: str,
    timeout: int,
    instance_ids: list[str] | None = None,
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "swebench.harness.run_evaluation",
        "--dataset_name",
        dataset_name,
        "--split",
        split,
        "--predictions_path",
        str(predictions_path),
        "--max_workers",
        str(max_workers),
        "--run_id",
        run_id,
        "--cache_level",
        cache_level,
        "--timeout",
        str(timeout),
    ]
    if instance_ids:
        command.extend(["--instance_ids", *instance_ids])
    return command


def _run_command(command: list[str], *, timeout: int = 60) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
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


def _probe_swebench_entrypoint() -> dict[str, Any]:
    return _run_command(
        [sys.executable, "-m", "swebench.harness.run_evaluation", "--help"],
        timeout=45,
    )


def _render_report(payload: dict[str, Any]) -> str:
    lines = [
        "# SWE-bench Official Harness Run",
        "",
        f"- Updated at: `{payload['updated_at']}`",
        f"- Status: `{payload['status']}`",
        f"- Dataset: `{payload['dataset_name']}`",
        f"- Split: `{payload['split']}`",
        f"- Predictions: `{payload['predictions_path']}`",
        f"- swebench installed: `{payload['preflight']['swebench_installed']}`",
        f"- swebench entrypoint OK: `{payload['preflight']['swebench_entrypoint_ok']}`",
        f"- Docker OK: `{payload['preflight']['docker_ok']}`",
        "",
        "## Command",
        "",
        "```powershell",
        " ".join(payload["evaluation_command"]),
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
    return "\n".join(lines)


async def run(
    *,
    dataset_name: str,
    split: str,
    predictions_path: Path,
    count: int,
    offset: int,
    model_name: str,
    generate: bool,
    execute: bool,
    max_workers: int,
    run_id: str,
    cache_level: str,
    timeout: int,
    instance_ids: list[str] | None = None,
) -> dict[str, Any]:
    predictions_path = predictions_path.resolve()
    generation_summary: dict[str, Any] | None = None
    if generate and not predictions_path.exists():
        generation_summary = await generate_predictions(
            dataset=dataset_name,
            split=split,
            count=count,
            offset=offset,
            output=predictions_path,
            model_name=model_name,
            max_problem_chars=9000,
        )

    docker_probe = _run_command(["docker", "version", "--format", "{{.Server.Version}}"], timeout=30)
    entrypoint_probe = _probe_swebench_entrypoint()
    preflight = {
        "swebench_installed": importlib.util.find_spec("swebench") is not None,
        "swebench_entrypoint_ok": entrypoint_probe.get("return_code") == 0,
        "swebench_entrypoint_probe": entrypoint_probe,
        "docker_ok": docker_probe.get("return_code") == 0,
        "docker_probe": docker_probe,
        "predictions_present": predictions_path.exists(),
    }
    evaluation_command = build_swebench_evaluation_command(
        dataset_name=dataset_name,
        split=split,
        predictions_path=predictions_path,
        max_workers=max_workers,
        run_id=run_id,
        cache_level=cache_level,
        timeout=timeout,
        instance_ids=instance_ids,
    )
    blocked_reasons = []
    if not preflight["swebench_installed"]:
        blocked_reasons.append("Python package `swebench` is not installed in the current environment.")
    if not preflight["swebench_entrypoint_ok"]:
        blocked_reasons.append(
            "SWE-bench official entrypoint failed in this environment; inspect `swebench_entrypoint_probe`."
        )
    if not preflight["docker_ok"]:
        blocked_reasons.append("Docker is not reachable from this environment.")
    if not preflight["predictions_present"]:
        blocked_reasons.append("Predictions JSONL is missing. Re-run with `--generate-predictions`.")
    if not execute:
        blocked_reasons.append("Official evaluation was not executed because `--execute` was not set.")

    run_result = None
    if execute and not blocked_reasons:
        run_result = _run_command(evaluation_command, timeout=max(timeout * max(1, count), timeout))

    status = "executed" if run_result else "blocked" if blocked_reasons else "ready"
    if run_result and run_result.get("return_code") != 0:
        status = "failed"
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "dataset_name": dataset_name,
        "split": split,
        "count": count,
        "offset": offset,
        "predictions_path": str(predictions_path),
        "generation_summary": generation_summary,
        "preflight": preflight,
        "evaluation_command": evaluation_command,
        "blocked_reasons": blocked_reasons,
        "run_result": run_result,
    }
    outputs_dir = ROOT / "runtime" / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)
    artifact_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = outputs_dir / f"swe_bench_official_harness_{artifact_id}.json"
    report_path = outputs_dir / f"swe_bench_official_harness_{artifact_id}.md"
    payload["json_path"] = str(json_path)
    payload["report_path"] = str(report_path)
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(_render_report(payload), encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run or preflight the official SWE-bench Docker harness.")
    parser.add_argument("--dataset-name", default="princeton-nlp/SWE-bench_Verified")
    parser.add_argument("--split", default="test")
    parser.add_argument("--predictions-path", type=Path, default=ROOT / "runtime" / "outputs" / "swe_bench_jarvis_predictions.jsonl")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--model-name", default="jarvis-local")
    parser.add_argument("--generate-predictions", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--max-workers", type=int, default=1)
    parser.add_argument("--run-id", default=datetime.now(timezone.utc).strftime("jarvis-%Y%m%dT%H%M%SZ"))
    parser.add_argument("--cache-level", default="env")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--instance-id", action="append", default=[])
    args = parser.parse_args()
    payload = asyncio.run(
        run(
            dataset_name=args.dataset_name,
            split=args.split,
            predictions_path=args.predictions_path,
            count=max(0, args.count),
            offset=max(0, args.offset),
            model_name=args.model_name,
            generate=args.generate_predictions,
            execute=args.execute,
            max_workers=max(1, args.max_workers),
            run_id=args.run_id,
            cache_level=args.cache_level,
            timeout=max(60, args.timeout),
            instance_ids=args.instance_id or None,
        )
    )
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0 if payload["status"] in {"ready", "executed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
