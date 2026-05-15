#!/usr/bin/env python3
"""
Goi nhanh Gemma4 qua Ollama (khong JARVIS stack).

Vi du:
  python scripts/gemma4_quick.py "Hom nay the gioi the nao?"
  python scripts/gemma4_quick.py --temperature 0.5 "Viet 1 cau tieng Viet."
  echo "Cau hoi" | python scripts/gemma4_quick.py

Bien moi truong:
  AUTOBOT_OLLAMA_URL   (mac dinh: http://localhost:11434/api/generate)
  AUTOBOT_GEMMA4_MODEL (mac dinh: gemma4:26b-moe-iq3xs)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import httpx  # noqa: E402

from ecosystem.config.settings import get_settings  # noqa: E402


def _utf8_stdio() -> None:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


def main() -> int:
    _utf8_stdio()
    p = argparse.ArgumentParser(description="Quick Gemma4 via Ollama")
    p.add_argument(
        "prompt",
        nargs="*",
        help="Prompt (neu bo trong: doc stdin)",
    )
    p.add_argument("--model", default=os.getenv("AUTOBOT_GEMMA4_MODEL", "gemma4:26b-moe-iq3xs"))
    p.add_argument("--temperature", type=float, default=0.2)
    p.add_argument("--num-ctx", type=int, default=None, help="Ghi de num_ctx (mac dinh: tu settings/.env)")
    p.add_argument("--raw", action="store_true", help="Khong dung ollama_model_options tu runtime.json")
    args = p.parse_args()

    settings = get_settings()
    url = os.getenv("AUTOBOT_OLLAMA_URL", settings.ollama_url)
    if args.prompt:
        text = " ".join(args.prompt).strip()
    else:
        text = sys.stdin.read().strip()
    if not text:
        print("Can prompt (tham so hoac stdin).", file=sys.stderr)
        return 2

    options: dict = {"temperature": float(args.temperature), "num_ctx": int(args.num_ctx or settings.model_num_ctx)}
    if not args.raw:
        extras = settings.ollama_model_options.get(args.model, {})
        options.update(extras)
        options["temperature"] = float(args.temperature)

    payload = {
        "model": args.model,
        "prompt": text,
        "stream": False,
        "options": options,
    }

    timeout = float(settings.ollama_generation_timeout)
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            data = r.json()
    except httpx.HTTPError as e:
        print(f"HTTP loi: {e}", file=sys.stderr)
        return 3

    out = (data.get("response") or "").strip()
    print(out)
    if os.getenv("AUTOBOT_GEMMA4_QUICK_DEBUG") == "1":
        print("\n--- meta ---", file=sys.stderr)
        print(json.dumps({k: data.get(k) for k in ("model", "eval_count", "total_duration") if k in data}, indent=2), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
