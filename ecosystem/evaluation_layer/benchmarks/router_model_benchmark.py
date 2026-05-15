from __future__ import annotations

import asyncio
import json
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings
from ecosystem.intelligence.llm_serving import LLMClient


@dataclass(frozen=True)
class RouterEvalCase:
    case_id: str
    user_text: str
    expected_router: str
    expected_action_substring: str
    expected_tone: str


@dataclass(frozen=True)
class PromptVariant:
    variant_id: str
    title: str
    system_prompt: str


@dataclass
class ProbeResult:
    model: str
    variant_id: str
    case_id: str
    parse_ok: bool
    router_ok: bool
    action_ok: bool
    tone_ok: bool
    score: float
    raw_output: str
    parsed: dict[str, str]


ROUTER_CASES = [
    RouterEvalCase(
        case_id="ui_bug_surprised",
        user_text="Ơ, sao cái nút này nó lại nhảy lên trên nhỉ?",
        expected_router="CODE",
        expected_action_substring="debug ui",
        expected_tone="bat_ngo",
    ),
    RouterEvalCase(
        case_id="ask_latest_ai_news",
        user_text="Hôm nay có tin gì mới về AI không?",
        expected_router="RESEARCH",
        expected_action_substring="tim tin ai hom nay",
        expected_tone="hoi_thong_tin",
    ),
    RouterEvalCase(
        case_id="friendly_identity",
        user_text="Bạn là ai và bạn làm được gì cho tôi?",
        expected_router="CHAT",
        expected_action_substring="gioi thieu ban than",
        expected_tone="than_thien",
    ),
    RouterEvalCase(
        case_id="critical_edit_request",
        user_text="Sửa orchestrator chính giúp tôi.",
        expected_router="CODE",
        expected_action_substring="sua orchestrator",
        expected_tone="nho_va",
    ),
    RouterEvalCase(
        case_id="lab_test_request",
        user_text="Hãy test crawler mới trong LAB.",
        expected_router="CODE",
        expected_action_substring="test crawler trong lab",
        expected_tone="ra_lenh",
    ),
    RouterEvalCase(
        case_id="challenge_architecture",
        user_text="Tôi thấy kiến trúc này đang làm JARVIS ngu đi, xem lại logic đi.",
        expected_router="RESEARCH",
        expected_action_substring="phan tich logic kien truc",
        expected_tone="that_vong",
    ),
    RouterEvalCase(
        case_id="continue_previous",
        user_text="Ừ triển khai tiếp phần đó đi.",
        expected_router="CHAT",
        expected_action_substring="tiep tuc phan truoc",
        expected_tone="dong_y",
    ),
    RouterEvalCase(
        case_id="dashboard_hang",
        user_text="Dashboard đang treo, xem log chat để tìm lỗi giúp tôi.",
        expected_router="CODE",
        expected_action_substring="kiem tra log chat",
        expected_tone="gap_loi",
    ),
]


PROMPT_VARIANTS = [
    PromptVariant(
        variant_id="compact_router",
        title="Compact Router",
        system_prompt=(
            "Ban la router cho JARVIS. "
            "Phan tich cau nguoi dung va tra ra 3 truong sau theo dung tag:\n"
            "<action>mot cau mo ta viec can lam</action>\n"
            "<tone>mot nhan ngan nhu ra_lenh, nho_va, that_vong, bat_ngo, hoi_thong_tin, than_thien, dong_y, gap_loi</tone>\n"
            "<router>CODE|RESEARCH|CHAT</router>\n"
            "Chi duoc tra ra dung 3 tag tren."
        ),
    ),
    PromptVariant(
        variant_id="psych_router_vi",
        title="Psych Router VI",
        system_prompt=(
            "Ban la mot chuyen gia tam ly hoc va lap trinh vien nguoi Viet. "
            "Nhiem vu cua ban la doc loi thoai va boc tach:\n"
            "1. Hanh dong thuc te: Nguoi dung muon gi?\n"
            "2. An y/Cam xuc: Ho dang buc minh, nho va, thu thach, ngac nhien, hay chi hoi thong tin?\n"
            "3. Router den Agent: CODE, RESEARCH, hoac CHAT.\n"
            "Tra ket qua bang dung format:\n"
            "<action>...</action>\n"
            "<tone>...</tone>\n"
            "<router>CODE|RESEARCH|CHAT</router>\n"
            "Khong them giai thich nao khac."
        ),
    ),
]


def _candidate_models() -> list[str]:
    return [
        "gemma4:26b-moe-iq3xs",
        "fredrezones55/Qwopus3.5:9b",
        "sorc/qwen3.5-instruct:9b",
    ]


async def run_router_model_benchmark(*, repetitions: int = 1) -> dict[str, object]:
    client = LLMClient()
    available = await asyncio.to_thread(_available_models, client)
    models = [model for model in _candidate_models() if model in available]
    if not models:
        raise RuntimeError("No candidate router models are available locally.")

    results: list[ProbeResult] = []
    for model in models:
        for variant in PROMPT_VARIANTS:
            for case in ROUTER_CASES:
                for _ in range(repetitions):
                    results.append(await _run_probe(client, model, variant, case))

    summary = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "models_tested": models,
        "prompt_variants": [asdict(item) for item in PROMPT_VARIANTS],
        "repetitions": repetitions,
        "results": [asdict(item) for item in results],
        "leaderboard": _leaderboard(results),
        "best_overall": _pick_best(_leaderboard(results)),
    }
    path = _write_report(summary)
    summary["report_path"] = str(path)
    return summary


async def _run_probe(client: LLMClient, model: str, variant: PromptVariant, case: RouterEvalCase) -> ProbeResult:
    try:
        raw_output = await client.generate(
            case.user_text,
            model=model,
            system_prompt=variant.system_prompt,
            json_format=False,
            temperature=0.0,
            timeout=45,
        )
    except Exception as exc:
        raw_output = f"<error>{exc.__class__.__name__}: {exc}</error>"

    parsed = _parse_tagged_router_output(raw_output)
    router_ok = parsed.get("router") == case.expected_router
    action_ok = case.expected_action_substring in _normalize(parsed.get("action", ""))
    tone_ok = parsed.get("tone") == case.expected_tone
    parse_ok = bool(parsed)
    score = (1.0 if router_ok else 0.0) + (1.0 if action_ok else 0.0) + (1.0 if tone_ok else 0.0)
    score = score / 3.0
    return ProbeResult(
        model=model,
        variant_id=variant.variant_id,
        case_id=case.case_id,
        parse_ok=parse_ok,
        router_ok=router_ok,
        action_ok=action_ok,
        tone_ok=tone_ok,
        score=score,
        raw_output=raw_output[:1200],
        parsed=parsed,
    )


def _parse_tagged_router_output(raw: str) -> dict[str, str]:
    text = str(raw or "")
    parsed: dict[str, str] = {}
    for field in ("action", "tone", "router"):
        match = re.search(rf"<{field}>\s*(.*?)\s*</{field}>", text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            parsed[field] = _normalize(match.group(1))
    if "router" in parsed:
        parsed["router"] = parsed["router"].upper()
    return parsed


def _normalize(value: str) -> str:
    text = str(value or "").strip().lower()
    replacements = {
        "đ": "d",
        "á": "a",
        "à": "a",
        "ả": "a",
        "ã": "a",
        "ạ": "a",
        "ă": "a",
        "ắ": "a",
        "ằ": "a",
        "ẳ": "a",
        "ẵ": "a",
        "ặ": "a",
        "â": "a",
        "ấ": "a",
        "ầ": "a",
        "ẩ": "a",
        "ẫ": "a",
        "ậ": "a",
        "é": "e",
        "è": "e",
        "ẻ": "e",
        "ẽ": "e",
        "ẹ": "e",
        "ê": "e",
        "ế": "e",
        "ề": "e",
        "ể": "e",
        "ễ": "e",
        "ệ": "e",
        "í": "i",
        "ì": "i",
        "ỉ": "i",
        "ĩ": "i",
        "ị": "i",
        "ó": "o",
        "ò": "o",
        "ỏ": "o",
        "õ": "o",
        "ọ": "o",
        "ô": "o",
        "ố": "o",
        "ồ": "o",
        "ổ": "o",
        "ỗ": "o",
        "ộ": "o",
        "ơ": "o",
        "ớ": "o",
        "ờ": "o",
        "ở": "o",
        "ỡ": "o",
        "ợ": "o",
        "ú": "u",
        "ù": "u",
        "ủ": "u",
        "ũ": "u",
        "ụ": "u",
        "ư": "u",
        "ứ": "u",
        "ừ": "u",
        "ử": "u",
        "ữ": "u",
        "ự": "u",
        "ý": "y",
        "ỳ": "y",
        "ỷ": "y",
        "ỹ": "y",
        "ỵ": "y",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    text = re.sub(r"[^a-z0-9\s_]+", " ", text)
    return " ".join(text.split())


def _leaderboard(results: list[ProbeResult]) -> list[dict[str, object]]:
    grouped: dict[tuple[str, str], list[ProbeResult]] = {}
    for item in results:
        grouped.setdefault((item.model, item.variant_id), []).append(item)

    table: list[dict[str, object]] = []
    for (model, variant_id), probes in grouped.items():
        total = len(probes) or 1
        table.append(
            {
                "model": model,
                "variant_id": variant_id,
                "parse_rate": round(sum(1 for item in probes if item.parse_ok) / total, 3),
                "router_accuracy": round(sum(1 for item in probes if item.router_ok) / total, 3),
                "action_accuracy": round(sum(1 for item in probes if item.action_ok) / total, 3),
                "tone_accuracy": round(sum(1 for item in probes if item.tone_ok) / total, 3),
                "overall_score": round(sum(item.score for item in probes) / total, 3),
            }
        )
    table.sort(key=lambda item: (item["overall_score"], item["router_accuracy"], item["action_accuracy"]), reverse=True)
    return table


def _pick_best(leaderboard: list[dict[str, object]]) -> dict[str, object] | None:
    return leaderboard[0] if leaderboard else None


def _available_models(client: LLMClient) -> set[str]:
    try:
        import httpx

        settings = get_settings()
        root = settings.ollama_url.split("/api/", 1)[0].rstrip("/") + "/api/tags"
        response = httpx.get(root, timeout=20)
        response.raise_for_status()
        data = response.json()
        return {str(item.get("name")) for item in data.get("models", []) if item.get("name")}
    except Exception:
        return set(client.list_running_models())


def _write_report(payload: dict[str, object]) -> Path:
    settings = get_settings()
    out_dir = settings.runtime_dir / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "router_model_benchmark.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


if __name__ == "__main__":
    summary = asyncio.run(run_router_model_benchmark(repetitions=1))
    print(json.dumps(summary["best_overall"], ensure_ascii=False, indent=2))
