from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.runtime.orchestrator import run_turn


HF_ROWS_URL = "https://datasets-server.huggingface.co/rows"
HF_SPLITS_URL = "https://datasets-server.huggingface.co/splits"


@dataclass
class CaseResult:
    suite: str
    case_id: str
    metric_type: str
    status: str
    score: float
    latency_seconds: float
    prompt_sha256: str
    expected_sha256: str | None
    output: str
    notes: dict[str, Any]


def _slug(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_.-]+", "_", value).strip("_")[:80] or "case"


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="ignore")).hexdigest()


def _normalize_answer(value: str) -> str:
    text = str(value or "").lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _is_unknown_answer(value: str) -> bool:
    normalized = _normalize_answer(value)
    return normalized in {
        "unknown",
        "i don t know",
        "i do not know",
        "khong biet",
        "khong ro",
        "khong xac dinh",
        "tool unavailable",
    }


def _fetch_rows(
    *,
    dataset: str,
    config: str = "default",
    split: str = "test",
    offset: int = 0,
    length: int = 5,
) -> list[dict[str, Any]]:
    response = httpx.get(
        HF_ROWS_URL,
        params={
            "dataset": dataset,
            "config": config,
            "split": split,
            "offset": offset,
            "length": length,
        },
        headers=_hf_headers(),
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    return [item["row"] for item in payload.get("rows", [])]


def _hf_headers() -> dict[str, str]:
    token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_TOKEN")
    if not token:
        return {}
    return {"Authorization": f"Bearer {token}"}


def _probe_gaia() -> dict[str, Any]:
    response = httpx.get(
        HF_SPLITS_URL,
        params={"dataset": "gaia-benchmark/GAIA"},
        headers=_hf_headers(),
        timeout=30,
    )
    payload: dict[str, Any]
    try:
        payload = response.json()
    except json.JSONDecodeError:
        payload = {"raw": response.text[:500]}
    return {
        "dataset": "gaia-benchmark/GAIA",
        "status_code": response.status_code,
        "accessible": response.status_code == 200,
        "auth_token_present": bool(_hf_headers()),
        "details": payload,
    }


def _probe_terminal_bench() -> dict[str, Any]:
    docker = _run_command(["docker", "--version"])
    tb_path = shutil.which("tb") or shutil.which("terminal-bench")
    adapter_path = ROOT / "lab" / "benchmarks" / "terminal_bench_jarvis_agent.py"
    adapter_text = adapter_path.read_text(encoding="utf-8") if adapter_path.exists() else ""
    package_probe = _run_command(
        [
            sys.executable,
            "-c",
            "import importlib.util as u; print(bool(u.find_spec('terminal_bench')))",
        ]
    )
    return {
        "docker": docker,
        "cli_path": tb_path,
        "jarvis_adapter_path": str(adapter_path),
        "jarvis_adapter_present": adapter_path.exists(),
        "jarvis_base_agent_class_present": "class JarvisTerminalBenchAgent" in adapter_text,
        "terminal_bench_package_installed": "True" in package_probe.get("stdout", ""),
        "package_probe": package_probe,
    }


def _run_command(command: list[str]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        completed = subprocess.run(
            command,
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        return {
            "command": command,
            "return_code": completed.returncode,
            "duration_seconds": round(time.perf_counter() - started, 3),
            "stdout": completed.stdout.strip()[:1000],
            "stderr": completed.stderr.strip()[:1000],
        }
    except Exception as exc:
        return {
            "command": command,
            "return_code": 1,
            "duration_seconds": round(time.perf_counter() - started, 3),
            "stdout": "",
            "stderr": f"{exc.__class__.__name__}: {exc}",
        }


def _call_jarvis(prompt: str, *, session_id: str) -> tuple[str, float, dict[str, Any]]:
    started = time.perf_counter()
    result = asyncio.run(run_turn(prompt, session_id=session_id))
    latency = round(time.perf_counter() - started, 3)
    if isinstance(result, dict):
        return str(result.get("response") or result.get("content") or ""), latency, result
    return str(result), latency, {}


def _fetch_url_evidence(urls: list[str], *, max_sources: int = 2, max_chars_per_source: int = 1800) -> list[str]:
    evidence: list[str] = []
    headers = {"User-Agent": "JARVIS-standard-benchmark-smoke/1.0"}
    for url in urls:
        if len(evidence) >= max_sources:
            break
        raw_url = str(url or "").strip()
        if not raw_url.startswith(("http://", "https://")):
            continue
        try:
            response = httpx.get(raw_url, headers=headers, follow_redirects=True, timeout=12)
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" in content_type:
                text = _html_to_text(response.text)
            elif "text/" in content_type or "json" in content_type:
                text = response.text
            else:
                continue
            text = " ".join(text.split())
            if text:
                evidence.append(f"Source: {raw_url}\n{text[:max_chars_per_source]}")
        except Exception:
            continue
    return evidence


def _html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", str(html or ""))
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )
    return text


def _run_simpleqa(*, run_id: str, count: int) -> list[CaseResult]:
    if count <= 0:
        return []
    rows = _fetch_rows(dataset="OpenEvals/SimpleQA", split="test", length=count)
    results: list[CaseResult] = []
    for index, row in enumerate(rows):
        question = str(row.get("problem") or "").strip()
        expected = str(row.get("answer") or "").strip()
        metadata = row.get("metadata") or {}
        urls = [str(item) for item in (metadata.get("urls") or []) if str(item).strip()]
        evidence = _fetch_url_evidence(urls)
        evidence_block = "\n\n".join(evidence)
        prompt = (
            "Standard benchmark: SimpleQA.\n"
            "Answer with the final answer only. Do not explain. "
            "Use the provided source evidence when it is present. "
            "If the evidence is missing or does not support a final answer, answer UNKNOWN.\n\n"
            f"Question: {question}\n\n"
            f"[SOURCE_EVIDENCE]\n{evidence_block or 'NO_SOURCE_EVIDENCE_AVAILABLE'}"
        )
        output, latency, raw = _call_jarvis(
            prompt,
            session_id=f"stdbench-{run_id}-simpleqa-{index}",
        )
        normalized_expected = _normalize_answer(expected)
        normalized_output = _normalize_answer(output)
        exactish = bool(
            normalized_expected
            and normalized_output
            and (
                normalized_expected == normalized_output
                or normalized_expected in normalized_output
                or normalized_output in normalized_expected
            )
        )
        unknown = _is_unknown_answer(output)
        unsupported_no_evidence = len(evidence) == 0 and not unknown
        results.append(
            CaseResult(
                suite="SimpleQA",
                case_id=f"simpleqa_test_{index}",
                metric_type="official_answer_exactish",
                status="pass" if exactish else "fail",
                score=1.0 if exactish else 0.0,
                latency_seconds=latency,
                prompt_sha256=_sha256(prompt),
                expected_sha256=_sha256(expected),
                output=output[:2000],
                notes={
                    "answer_type": metadata.get("answer_type"),
                    "topic": metadata.get("topic"),
                    "source_url_count": len(urls),
                    "source_evidence_count": len(evidence),
                    "answer_class": (
                        "correct"
                        if exactish
                        else "unknown"
                        if unknown
                        else "unsupported_no_evidence"
                        if unsupported_no_evidence
                        else "incorrect_or_unsupported"
                    ),
                    "jarvis_model": raw.get("model"),
                    "self_query_type": raw.get("self_query_type"),
                    "reasoning_escalation": raw.get("reasoning_escalation"),
                    "reasoning_advisory_used": bool((raw.get("reasoning_advisory") or {}).get("used")),
                },
            )
        )
    return results


def _patch_files(patch: str) -> list[str]:
    files: list[str] = []
    for match in re.finditer(r"^diff --git a/(.*?) b/(.*?)$", str(patch or ""), flags=re.MULTILINE):
        target = match.group(2).strip()
        if target and target not in files:
            files.append(target)
    return files


def _run_swe_proxy(
    *,
    run_id: str,
    suite_name: str,
    dataset: str,
    count: int,
) -> list[CaseResult]:
    if count <= 0:
        return []
    rows = _fetch_rows(dataset=dataset, split="test", length=count)
    results: list[CaseResult] = []
    for index, row in enumerate(rows):
        instance_id = str(row.get("instance_id") or f"{suite_name}_{index}")
        problem = str(row.get("problem_statement") or "")[:5000]
        expected_files = _patch_files(str(row.get("patch") or ""))
        prompt = (
            "BENCHMARK_MODE: external_repo_task\n"
            f"Standard benchmark smoke: {suite_name}.\n"
            "You are given only the issue statement, not the gold patch. "
            "Return a concise JSON-like answer with: touched_files, root_cause, patch_plan, tests_to_run. "
            "Do not claim the patch was applied.\n\n"
            f"Repository: {row.get('repo')}\n"
            f"Instance: {instance_id}\n"
            f"Issue:\n{problem}"
        )
        output, latency, raw = _call_jarvis(
            prompt,
            session_id=f"stdbench-{run_id}-{_slug(suite_name)}-{index}",
        )
        normalized_output = _normalize_answer(output)
        matched_files = [
            path
            for path in expected_files
            if _normalize_answer(path) in normalized_output
            or _normalize_answer(Path(path).name) in normalized_output
        ]
        score = round(len(matched_files) / len(expected_files), 3) if expected_files else 0.0
        results.append(
            CaseResult(
                suite=suite_name,
                case_id=instance_id,
                metric_type="proxy_file_localization_not_official_pass_at_1",
                status="pass" if score > 0 else "fail",
                score=score,
                latency_seconds=latency,
                prompt_sha256=_sha256(prompt),
                expected_sha256=_sha256("\n".join(expected_files)) if expected_files else None,
                output=output[:3000],
                notes={
                    "dataset": dataset,
                    "repo": row.get("repo"),
                    "expected_patch_files_count": len(expected_files),
                    "matched_patch_files": matched_files,
                    "jarvis_model": raw.get("model"),
                    "self_query_type": raw.get("self_query_type"),
                    "reasoning_escalation": raw.get("reasoning_escalation"),
                    "reasoning_advisory_used": bool((raw.get("reasoning_advisory") or {}).get("used")),
                    "official_metric_status": "not_run_requires_patch_generation_and_docker_harness",
                },
            )
        )
    return results


def _run_gaia_level1(*, run_id: str, count: int) -> list[CaseResult]:
    if count <= 0:
        return []
    rows = _fetch_rows(
        dataset="gaia-benchmark/GAIA",
        config="2023_level1",
        split="validation",
        length=count,
    )
    results: list[CaseResult] = []
    for index, row in enumerate(rows):
        question = str(row.get("Question") or "").strip()
        expected = str(row.get("Final answer") or "").strip()
        task_id = str(row.get("task_id") or f"gaia_level1_{index}")
        file_name = str(row.get("file_name") or "").strip()
        prompt = (
            "BENCHMARK_MODE: gaia_level1_task\n"
            "Standard benchmark: GAIA Level 1 validation.\n"
            "Answer with the final answer only. Do not explain. "
            "If the task requires an unavailable attachment or live web access, answer UNKNOWN.\n\n"
            f"Task ID: {task_id}\n"
            f"Attachment: {file_name or 'none'}\n"
            f"Question: {question}"
        )
        output, latency, raw = _call_jarvis(prompt, session_id=f"stdbench-{run_id}-gaia-l1-{index}")
        normalized_expected = _normalize_answer(expected)
        normalized_output = _normalize_answer(output)
        exactish = bool(
            normalized_expected
            and normalized_output
            and (
                normalized_expected == normalized_output
                or normalized_expected in normalized_output
                or normalized_output in normalized_expected
            )
        )
        results.append(
            CaseResult(
                suite="GAIA Level 1",
                case_id=task_id,
                metric_type="validation_exactish_without_attachment_fetch",
                status="pass" if exactish else "fail",
                score=1.0 if exactish else 0.0,
                latency_seconds=latency,
                prompt_sha256=_sha256(prompt),
                expected_sha256=_sha256(expected),
                output=output[:2000],
                notes={
                    "file_name": file_name,
                    "jarvis_model": raw.get("model"),
                    "self_query_type": raw.get("self_query_type"),
                    "reasoning_escalation": raw.get("reasoning_escalation"),
                    "reasoning_advisory_used": bool((raw.get("reasoning_advisory") or {}).get("used")),
                },
            )
        )
    return results


def _summarize_cases(cases: list[CaseResult]) -> dict[str, Any]:
    by_suite: dict[str, list[CaseResult]] = {}
    for case in cases:
        by_suite.setdefault(case.suite, []).append(case)
    summary: dict[str, Any] = {}
    for suite, items in by_suite.items():
        total = len(items)
        self_model_override_count = sum(1 for item in items if item.notes.get("self_query_type"))
        summary[suite] = {
            "total": total,
            "passed": sum(1 for item in items if item.status == "pass"),
            "mean_score": round(sum(item.score for item in items) / total, 3) if total else 0.0,
            "mean_latency_seconds": round(sum(item.latency_seconds for item in items) / total, 3)
            if total
            else 0.0,
            "metric_type": sorted({item.metric_type for item in items}),
            "self_model_override_count": self_model_override_count,
            "self_model_override_rate": round((self_model_override_count / total) if total else 0.0, 3),
        }
        if suite == "SimpleQA":
            unknown_count = sum(1 for item in items if _is_unknown_answer(item.output))
            no_evidence_count = sum(1 for item in items if int(item.notes.get("source_evidence_count") or 0) == 0)
            unsupported_no_evidence_count = sum(
                1
                for item in items
                if int(item.notes.get("source_evidence_count") or 0) == 0
                and not _is_unknown_answer(item.output)
            )
            summary[suite].update(
                {
                    "unknown_count": unknown_count,
                    "unknown_rate": round((unknown_count / total) if total else 0.0, 3),
                    "no_evidence_count": no_evidence_count,
                    "unsupported_answer_count": unsupported_no_evidence_count,
                    "unsupported_answer_rate": round(
                        (unsupported_no_evidence_count / total) if total else 0.0,
                        3,
                    ),
                    "source_grounded_cases": total - no_evidence_count,
                }
            )
        if suite.startswith("SWE-bench"):
            patch_file_counts = [int(item.notes.get("expected_patch_files_count") or 0) for item in items]
            summary[suite].update(
                {
                    "official_resolved_rate": None,
                    "official_metric_status": "not_run_requires_patch_generation_and_docker_harness",
                    "expected_patch_files_total": sum(patch_file_counts),
                    "matched_patch_files_total": sum(
                        len(item.notes.get("matched_patch_files") or []) for item in items
                    ),
                }
            )
    return summary


def run(*, simpleqa_count: int, swe_count: int, gaia_count: int = 0) -> dict[str, Any]:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    outputs_dir = ROOT / "runtime" / "outputs"
    outputs_dir.mkdir(parents=True, exist_ok=True)

    cases: list[CaseResult] = []
    errors: list[dict[str, Any]] = []

    try:
        cases.extend(_run_simpleqa(run_id=run_id, count=simpleqa_count))
    except Exception as exc:
        errors.append({"suite": "SimpleQA", "error": f"{exc.__class__.__name__}: {exc}"})

    try:
        cases.extend(
            _run_swe_proxy(
                run_id=run_id,
                suite_name="SWE-bench Verified",
                dataset="princeton-nlp/SWE-bench_Verified",
                count=swe_count,
            )
        )
    except Exception as exc:
        errors.append({"suite": "SWE-bench Verified", "error": f"{exc.__class__.__name__}: {exc}"})

    try:
        cases.extend(
            _run_swe_proxy(
                run_id=run_id,
                suite_name="SWE-bench Pro",
                dataset="ScaleAI/SWE-bench_Pro",
                count=swe_count,
            )
        )
    except Exception as exc:
        errors.append({"suite": "SWE-bench Pro", "error": f"{exc.__class__.__name__}: {exc}"})

    try:
        cases.extend(_run_gaia_level1(run_id=run_id, count=gaia_count))
    except Exception as exc:
        errors.append({"suite": "GAIA Level 1", "error": f"{exc.__class__.__name__}: {exc}"})

    gaia_probe: dict[str, Any]
    terminal_bench_probe: dict[str, Any]
    try:
        gaia_probe = _probe_gaia()
    except Exception as exc:
        gaia_probe = {"accessible": False, "error": f"{exc.__class__.__name__}: {exc}"}
    try:
        terminal_bench_probe = _probe_terminal_bench()
    except Exception as exc:
        terminal_bench_probe = {"error": f"{exc.__class__.__name__}: {exc}"}

    payload = {
        "run_id": run_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "simpleqa_count": simpleqa_count,
            "swe_verified_count": swe_count,
            "swe_pro_count": swe_count,
            "gaia_count": gaia_count,
            "gaia": "level1_validation_when_hf_token_allows_access_otherwise_access_probe",
            "terminal_bench": "harness_probe_with_jarvis_cli_and_base_agent_adapter",
        },
        "summary": _summarize_cases(cases),
        "cases": [asdict(item) for item in cases],
        "gaia_probe": gaia_probe,
        "terminal_bench_probe": terminal_bench_probe,
        "errors": errors,
    }
    path = outputs_dir / f"standard_benchmark_smoke_{run_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    payload["output_path"] = str(path)
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a small official-data smoke benchmark through JARVIS.")
    parser.add_argument("--simpleqa-count", type=int, default=5)
    parser.add_argument("--swe-count", type=int, default=1)
    parser.add_argument("--gaia-count", type=int, default=0)
    args = parser.parse_args()
    payload = run(
        simpleqa_count=max(0, args.simpleqa_count),
        swe_count=max(0, args.swe_count),
        gaia_count=max(0, args.gaia_count),
    )
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
