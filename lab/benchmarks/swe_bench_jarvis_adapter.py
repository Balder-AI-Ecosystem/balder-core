from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.runtime.orchestrator import run_turn


HF_ROWS_URL = "https://datasets-server.huggingface.co/rows"


def _hf_headers() -> dict[str, str]:
    token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN")
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _fetch_rows(*, dataset: str, split: str, count: int, offset: int) -> list[dict[str, Any]]:
    response = httpx.get(
        HF_ROWS_URL,
        params={
            "dataset": dataset,
            "config": "default",
            "split": split,
            "offset": offset,
            "length": count,
        },
        headers=_hf_headers(),
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    return [item["row"] for item in payload.get("rows", [])]


def _build_prompt(row: dict[str, Any], *, max_problem_chars: int) -> str:
    problem = str(row.get("problem_statement") or "")[:max_problem_chars]
    hints = str(row.get("hints_text") or row.get("requirements") or "").strip()
    interface = str(row.get("interface") or "").strip()
    tests = str(row.get("FAIL_TO_PASS") or row.get("fail_to_pass") or "").strip()
    pass_tests = str(row.get("PASS_TO_PASS") or row.get("pass_to_pass") or "").strip()
    return (
        "BENCHMARK_MODE: external_repo_task\n"
        "SWE_BENCH_AGENT_MODE: generate_patch_prediction\n"
        "You are solving an external SWE-bench task, not inspecting the local JARVIS repository.\n"
        "Return a unified diff only. Do not include markdown fences, prose, or explanations. "
        "If you cannot produce a valid patch from the provided issue alone, return an empty string.\n\n"
        f"Repository: {row.get('repo')}\n"
        f"Instance: {row.get('instance_id')}\n"
        f"Base commit: {row.get('base_commit')}\n"
        f"Interface: {interface or 'not provided'}\n"
        f"FAIL_TO_PASS: {tests or 'not provided'}\n"
        f"PASS_TO_PASS: {pass_tests or 'not provided'}\n"
        f"Hints/requirements: {hints or 'none'}\n\n"
        f"Issue:\n{problem}"
    )


def _extract_unified_diff(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    if "```" in raw:
        fenced = re.search(r"```(?:diff)?\s*(.*?)```", raw, flags=re.DOTALL | re.IGNORECASE)
        if fenced:
            raw = fenced.group(1).strip()
    marker = raw.find("diff --git ")
    if marker >= 0:
        return raw[marker:].strip()
    if raw.startswith("--- ") and "\n+++ " in raw:
        return raw
    return ""


async def _predict(row: dict[str, Any], *, model_name: str, max_problem_chars: int) -> dict[str, Any]:
    prompt = _build_prompt(row, max_problem_chars=max_problem_chars)
    started = time.perf_counter()
    result = await run_turn(prompt, session_id=f"swebench-{row.get('instance_id')}")
    latency = round(time.perf_counter() - started, 3)
    content = str((result or {}).get("content") or "")
    patch = _extract_unified_diff(content)
    return {
        "instance_id": str(row.get("instance_id") or ""),
        "model_name_or_path": model_name,
        "model_patch": patch,
        "metadata": {
            "repo": row.get("repo"),
            "base_commit": row.get("base_commit"),
            "latency_seconds": latency,
            "jarvis_model": (result or {}).get("model"),
            "self_query_type": (result or {}).get("self_query_type"),
            "patch_extracted": bool(patch),
        },
    }


async def run(
    *,
    dataset: str,
    split: str,
    count: int,
    offset: int,
    output: Path,
    model_name: str,
    max_problem_chars: int,
) -> dict[str, Any]:
    rows = _fetch_rows(dataset=dataset, split=split, count=count, offset=offset)
    output.parent.mkdir(parents=True, exist_ok=True)
    predictions: list[dict[str, Any]] = []
    for row in rows:
        predictions.append(
            await _predict(row, model_name=model_name, max_problem_chars=max_problem_chars)
        )
    with output.open("w", encoding="utf-8") as handle:
        for prediction in predictions:
            handle.write(json.dumps(prediction, ensure_ascii=False) + "\n")
    summary_path = output.with_suffix(".summary.json")
    summary = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": dataset,
        "split": split,
        "count": len(predictions),
        "offset": offset,
        "output": str(output),
        "patch_predictions": sum(1 for item in predictions if item.get("model_patch")),
        "self_model_overrides": sum(
            1 for item in predictions if item.get("metadata", {}).get("self_query_type")
        ),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate SWE-bench prediction JSONL via JARVIS.")
    parser.add_argument("--dataset", default="princeton-nlp/SWE-bench_Verified")
    parser.add_argument("--split", default="test")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--output", type=Path, default=ROOT / "runtime" / "outputs" / "swe_bench_jarvis_predictions.jsonl")
    parser.add_argument("--model-name", default="jarvis-local")
    parser.add_argument("--max-problem-chars", type=int, default=9000)
    args = parser.parse_args()
    summary = asyncio.run(
        run(
            dataset=args.dataset,
            split=args.split,
            count=max(0, args.count),
            offset=max(0, args.offset),
            output=args.output,
            model_name=args.model_name,
            max_problem_chars=max(1000, args.max_problem_chars),
        )
    )
    print(json.dumps(summary, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
