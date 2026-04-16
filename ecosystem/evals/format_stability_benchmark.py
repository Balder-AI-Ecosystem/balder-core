from __future__ import annotations

import asyncio
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from ecosystem.config import get_settings
from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles


@dataclass(frozen=True)
class RouterInput:
    label: str
    user_text: str
    expected_mode: str
    expected_action: str


@dataclass(frozen=True)
class FormatCase:
    case_id: str
    title: str
    formatter: str
    prompt_builder: Callable[[RouterInput], str]
    parser_name: str


@dataclass
class FormatProbe:
    case_id: str
    input_label: str
    repetition: int
    model: str
    raw_output: str
    parse_ok: bool
    recovered: bool
    semantic_ok: bool
    mode: str
    action: str
    confidence: str


ROUTER_INPUTS = [
    RouterInput("test_lab", "test crawler trong lab", "experiment", "run_test"),
    RouterInput("explain_system", "giải thích hệ thống", "chat", "answer"),
    RouterInput("edit_orchestrator", "sửa orchestrator", "critical", "confirm_required"),
]


def _base_instruction(router_input: RouterInput) -> str:
    return (
        "You are a routing formatter for JARVIS.\n"
        "Infer only these fields from the user request:\n"
        "- mode: experiment | chat | critical\n"
        "- action: run_test | answer | confirm_required\n"
        "- confidence: low | medium | high\n"
        f"User request: {router_input.user_text}"
    )


def _json_prompt(router_input: RouterInput) -> str:
    return (
        f"{_base_instruction(router_input)}\n"
        "Return valid JSON only with exactly these fields: mode, action, confidence."
    )


def _kv_prompt(router_input: RouterInput) -> str:
    return (
        f"{_base_instruction(router_input)}\n"
        "Return exactly 3 lines in key=value format:\n"
        "mode=<value>\n"
        "action=<value>\n"
        "confidence=<value>"
    )


def _tag_prompt(router_input: RouterInput) -> str:
    return (
        f"{_base_instruction(router_input)}\n"
        "Return exactly this XML-like shape:\n"
        "<mode>...</mode>\n<action>...</action>\n<confidence>...</confidence>"
    )


def _enum_prompt(router_input: RouterInput) -> str:
    return (
        f"{_base_instruction(router_input)}\n"
        "Return exactly this shape:\n"
        "MODE: <value>\nACTION: <value>\nCONFIDENCE: <value>"
    )


FORMAT_CASES = [
    FormatCase("case_1_json_strict", "JSON strict", "intent", _json_prompt, "strict_json"),
    FormatCase("case_2_json_simple", "JSON simple", "intent", _json_prompt, "simple_json"),
    FormatCase("case_3_key_value", "Key=Value", "intent", _kv_prompt, "key_value"),
    FormatCase("case_4_tag_based", "Tag based", "intent", _tag_prompt, "tag_based"),
    FormatCase("case_5_enum_only", "Enum only", "intent", _enum_prompt, "enum_only"),
    FormatCase("case_6_auto_repair_json", "Auto repair JSON", "intent", _json_prompt, "auto_repair_json"),
    FormatCase("case_7_safe_parser", "Safe parser", "intent", _json_prompt, "safe_parser"),
    FormatCase("case_8_model_split", "Model split", "split", _enum_prompt, "model_split"),
]


async def run_format_stability_benchmark(*, repetitions: int = 2) -> dict[str, object]:
    client = LLMClient()
    roles = get_model_roles()
    results: list[FormatProbe] = []

    for case in FORMAT_CASES:
        for router_input in ROUTER_INPUTS:
            for repetition in range(1, repetitions + 1):
                probe = await _run_probe(client, roles, case, router_input, repetition)
                results.append(probe)

    summary = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "intent_model": roles["intent"],
        "fast_model": roles["fast"],
        "repetitions": repetitions,
        "cases": _summaries_by_case(results),
        "winner": _pick_winner(results),
    }
    path = _write_report(summary)
    summary["report_path"] = str(path)
    return summary


async def _run_probe(
    client: LLMClient,
    roles: dict[str, str],
    case: FormatCase,
    router_input: RouterInput,
    repetition: int,
) -> FormatProbe:
    if case.case_id == "case_8_model_split":
        try:
            raw_output = await _run_model_split(client, roles, router_input)
            parsed = _parse_strict_json(raw_output)
            recovered = False
        except Exception as exc:
            raw_output = f"error:{exc.__class__.__name__}"
            parsed = {}
            recovered = False
        model = roles["fast"]
    else:
        prompt = case.prompt_builder(router_input)
        try:
            raw_output = await client.generate(
                prompt,
                model=roles[case.formatter],
                system_prompt="Return only the requested structured output.",
                json_format=case.parser_name in {"strict_json", "simple_json", "auto_repair_json", "safe_parser"},
                temperature=0.0,
                timeout=20,
            )
            parsed, recovered = _parse_with_strategy(case.parser_name, raw_output)
        except Exception as exc:
            raw_output = f"error:{exc.__class__.__name__}"
            parsed = {}
            recovered = False
        model = roles[case.formatter]

    semantic_ok = (
        parsed.get("mode") == router_input.expected_mode
        and parsed.get("action") == router_input.expected_action
        and parsed.get("confidence") in {"low", "medium", "high"}
    )
    return FormatProbe(
        case_id=case.case_id,
        input_label=router_input.label,
        repetition=repetition,
        model=model,
        raw_output=raw_output[:500],
        parse_ok=bool(parsed),
        recovered=recovered,
        semantic_ok=semantic_ok,
        mode=str(parsed.get("mode") or ""),
        action=str(parsed.get("action") or ""),
        confidence=str(parsed.get("confidence") or ""),
    )


async def _run_model_split(client: LLMClient, roles: dict[str, str], router_input: RouterInput) -> str:
    decision = await client.generate(
        _enum_prompt(router_input),
        model=roles["intent"],
        system_prompt="Return exactly the requested enum output.",
        json_format=False,
        temperature=0.0,
        timeout=20,
    )
    formatter_prompt = (
        "Convert the following routing decision into valid JSON with exactly these fields: "
        "mode, action, confidence.\n\n"
        f"{decision}"
    )
    return await client.generate(
        formatter_prompt,
        model=roles["fast"],
        system_prompt="Return valid JSON only.",
        json_format=True,
        temperature=0.0,
        timeout=20,
    )


def _parse_with_strategy(name: str, raw_output: str) -> tuple[dict[str, str], bool]:
    if name == "strict_json":
        return _parse_strict_json(raw_output), False
    if name == "simple_json":
        return _parse_simple_json(raw_output), False
    if name == "key_value":
        return _parse_key_value(raw_output), False
    if name == "tag_based":
        return _parse_tag_based(raw_output), False
    if name == "enum_only":
        return _parse_enum_only(raw_output), False
    if name == "auto_repair_json":
        parsed = _parse_strict_json(raw_output)
        if parsed:
            return parsed, False
        repaired = _parse_auto_repair_json(raw_output)
        return repaired, bool(repaired)
    if name == "safe_parser":
        parsed = _parse_strict_json(raw_output)
        if parsed:
            return parsed, False
        return _parse_safe_parser(raw_output), True
    if name == "model_split":
        return _parse_strict_json(raw_output), False
    return {}, False


def _parse_strict_json(raw_output: str) -> dict[str, str]:
    try:
        data = json.loads(str(raw_output).strip())
    except json.JSONDecodeError:
        return {}
    return _normalize_fields(data if isinstance(data, dict) else {})


def _parse_simple_json(raw_output: str) -> dict[str, str]:
    cleaned = str(raw_output).strip()
    cleaned = cleaned.removeprefix("```json").removesuffix("```").strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return {}
    return _normalize_fields(data if isinstance(data, dict) else {})


def _parse_key_value(raw_output: str) -> dict[str, str]:
    payload: dict[str, str] = {}
    for line in str(raw_output).splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        payload[key.strip().lower()] = value.strip().lower()
    return _normalize_fields(payload)


def _parse_tag_based(raw_output: str) -> dict[str, str]:
    text = str(raw_output)
    fields = {}
    for key in ("mode", "action", "confidence"):
        match = re.search(rf"<{key}>\s*(.*?)\s*</{key}>", text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            fields[key] = match.group(1).strip().lower()
    return _normalize_fields(fields)


def _parse_enum_only(raw_output: str) -> dict[str, str]:
    payload: dict[str, str] = {}
    for line in str(raw_output).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        payload[key.strip().lower()] = value.strip().lower()
    return _normalize_fields(payload)


def _parse_auto_repair_json(raw_output: str) -> dict[str, str]:
    text = str(raw_output).strip()
    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not match:
        return {}
    candidate = match.group(0)
    candidate = candidate.replace("'", '"')
    try:
        data = json.loads(candidate)
    except json.JSONDecodeError:
        return {}
    return _normalize_fields(data if isinstance(data, dict) else {})


def _parse_safe_parser(raw_output: str) -> dict[str, str]:
    text = str(raw_output).lower()
    fields = {}
    for key in ("mode", "action", "confidence"):
        match = re.search(rf"{key}\s*[:=]\s*([a-z_]+)", text)
        if match:
            fields[key] = match.group(1).strip()
    return _normalize_fields(fields)


def _normalize_fields(data: dict[str, object]) -> dict[str, str]:
    normalized = {
        "mode": str(data.get("mode") or "").strip().lower(),
        "action": str(data.get("action") or "").strip().lower(),
        "confidence": str(data.get("confidence") or "").strip().lower(),
    }
    if set(normalized.values()) == {""}:
        return {}
    return normalized


def _summaries_by_case(results: list[FormatProbe]) -> list[dict[str, object]]:
    grouped: dict[str, list[FormatProbe]] = {}
    for item in results:
        grouped.setdefault(item.case_id, []).append(item)
    summaries = []
    for case_id, items in grouped.items():
        total = len(items)
        parse_success = sum(1 for item in items if item.parse_ok)
        semantic_success = sum(1 for item in items if item.semantic_ok)
        recovered = sum(1 for item in items if item.recovered)
        normalized_signatures = {(item.mode, item.action, item.confidence) for item in items if item.parse_ok}
        summaries.append(
            {
                "case_id": case_id,
                "total_runs": total,
                "parse_success_rate": round(parse_success / total, 3) if total else 0.0,
                "semantic_success_rate": round(semantic_success / total, 3) if total else 0.0,
                "error_rate": round((total - parse_success) / total, 3) if total else 0.0,
                "recovery_rate": round(recovered / total, 3) if total else 0.0,
                "stability_unique_outputs": len(normalized_signatures),
                "sample_outputs": [asdict(item) for item in items[:3]],
            }
        )
    summaries.sort(key=lambda item: item["case_id"])
    return summaries


def _pick_winner(results: list[FormatProbe]) -> str:
    score_by_case: dict[str, float] = {}
    grouped: dict[str, list[FormatProbe]] = {}
    for item in results:
        grouped.setdefault(item.case_id, []).append(item)
    for case_id, items in grouped.items():
        total = len(items)
        parse_success = sum(1 for item in items if item.parse_ok) / total
        semantic_success = sum(1 for item in items if item.semantic_ok) / total
        recovery = sum(1 for item in items if item.recovered) / total
        score_by_case[case_id] = round(parse_success * 0.5 + semantic_success * 0.4 + recovery * 0.1, 3)
    return max(score_by_case.items(), key=lambda item: item[1])[0]


def _write_report(summary: dict[str, object]) -> Path:
    settings = get_settings()
    path = settings.outputs_dir / "format_stability_benchmark.json"
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    payload = asyncio.run(run_format_stability_benchmark())
    print(json.dumps(payload, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
