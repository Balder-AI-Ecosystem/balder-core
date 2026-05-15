"""HTTP smoke + tiered checks against a running uvicorn (real runtime).

Usage:
  python scripts/runtime_live_smoke.py [--base-url http://127.0.0.1:8002] [--skip-chat]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:
    pass


def _headers() -> dict[str, str]:
    key = str(os.getenv("AUTOBOT_API_KEY", "") or "").strip()
    if key:
        return {"X-API-Key": key}
    return {}


def _ok(name: str, resp: httpx.Response, *, expect: int = 200) -> str | None:
    if resp.status_code != expect:
        body = (resp.text or "")[:400]
        return f"{name}: expected HTTP {expect}, got {resp.status_code}: {body}"
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8002")
    parser.add_argument(
        "--skip-chat",
        action="store_true",
        help="Only tiers 1–2 (HTTP + graph); skip POST /chat (saves several minutes).",
    )
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    hdrs = _headers()
    errors: list[str] = []
    session = f"live-smoke-{int(time.time())}"

    print(f"Base URL: {base}")
    if hdrs:
        print("Using X-API-Key from environment.")

    # Default client: most read endpoints respond within a few seconds.
    # `/runtime/debug` aggregates many snapshots + optional GUI probe and often needs 20–60s.
    slow_paths = frozenset({"/runtime/debug"})

    with httpx.Client(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
        # Tier 1 — static / health
        for path, label in [
            ("/health", "GET /health"),
            ("/", "GET /"),
            ("/dashboard", "GET /dashboard"),
            ("/openapi.json", "GET /openapi.json"),
        ]:
            try:
                r = client.get(f"{base}{path}", headers={**hdrs, "Accept": "*/*"})
                err = _ok(label, r)
                if err:
                    errors.append(err)
                else:
                    print(f"OK  {label} ({len(r.content)} bytes)")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{label}: {exc}\n{traceback.format_exc()}")

        # Tier 2 — read-only runtime surfaces
        for path, label in [
            ("/runtime/preflight", "GET /runtime/preflight"),
            ("/runtime/debug", "GET /runtime/debug"),
            ("/autonomy/status", "GET /autonomy/status"),
            ("/tools/registry", "GET /tools/registry"),
            ("/knowledge/status", "GET /knowledge/status"),
            ("/chat/events?limit=10", "GET /chat/events"),
            ("/governance/canary", "GET /governance/canary"),
            ("/traces/live", "GET /traces/live"),
            ("/repo-graph/data", "GET /repo-graph/data"),
        ]:
            try:
                req_timeout = 90.0 if path in slow_paths else 30.0
                r = client.get(
                    f"{base}{path}",
                    headers={**hdrs, "Accept": "application/json"},
                    timeout=httpx.Timeout(req_timeout, connect=10.0),
                )
                err = _ok(label, r)
                if err:
                    errors.append(err)
                else:
                    extra = f" ({len(r.content)} bytes)" if path in slow_paths else ""
                    print(f"OK  {label}{extra}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{path}: {exc}\n{traceback.format_exc()}")

        # Tier 2b — repo scope resolution (CPU / graph; keep task small)
        try:
            r = client.post(
                f"{base}/repo-graph/resolve-scope",
                headers={**hdrs, "Content-Type": "application/json", "Accept": "application/json"},
                json={
                    "task_text": "Fix timeout in runtime debug snapshot",
                    "current_file": "apps/api.py",
                    "mode": "plan",
                    "max_initial_files": 4,
                    "max_scope_expansion": 1,
                },
                timeout=httpx.Timeout(60.0, connect=10.0),
            )
            err = _ok("POST /repo-graph/resolve-scope", r)
            if err:
                errors.append(err)
            else:
                body = r.json()
                keys = list(body.keys())[:8] if isinstance(body, dict) else []
                print(f"OK  POST /repo-graph/resolve-scope (keys: {keys})")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"POST /repo-graph/resolve-scope: {exc}\n{traceback.format_exc()}")

    if args.skip_chat:
        print("\nSkipped POST /chat (--skip-chat).")
        if errors:
            print("\n--- ERRORS ---")
            for e in errors:
                print(e)
            return 1
        print("\nAll non-chat tiers completed without failures.")
        return 0

    # Tier 3+ — chat (long timeouts, separate client).
    # API chat timeout is up to ~300s (see apps.api._chat_turn_timeout_seconds); use a bit of headroom.
    chat_timeout = httpx.Timeout(320.0, connect=10.0)
    scenarios: list[tuple[str, str, str, str]] = [
        ("auto_web_url", "auto", "Read and summarize https://example.com for me.", "Dashboard web URL read"),
        ("chat_simple", "chat", "Say only the word pong in English.", "Simple chat turn"),
        ("auto_greeting", "auto", "Chao ban, ban la ai?", "Auto mode short"),
        ("actions_stub", "actions", "Mo notepad tren may", "Actions mode (execution may be off)"),
    ]

    with httpx.Client(timeout=chat_timeout) as client:
        for key, mode, message, desc in scenarios:
            label = f"POST /chat [{key}]"
            print(f"…  {desc} ({key}) …")
            t0 = time.monotonic()
            try:
                r = client.post(
                    f"{base}/chat",
                    headers={**hdrs, "Content-Type": "application/json", "Accept": "application/json"},
                    json={"message": message, "session_id": f"{session}-{key}", "chat_mode": mode},
                )
                dt = time.monotonic() - t0
                if r.status_code != 200:
                    errors.append(f"{label}: HTTP {r.status_code} {(r.text or '')[:500]}")
                    print(f"FAIL {label} {dt:.1f}s HTTP {r.status_code}")
                    continue
                data = r.json()
                content = str(data.get("content") or "")
                if key == "auto_web_url":
                    route_endpoint = str(data.get("route_endpoint") or "")
                    navigation_read = data.get("navigation_read") if isinstance(data.get("navigation_read"), dict) else {}
                    tool_status = str(navigation_read.get("tool_status") or "")
                    visual_fallback_used = bool(navigation_read.get("visual_fallback_used"))
                    model = str(data.get("model") or "")
                    if route_endpoint != "web.read.target":
                        errors.append(f"{label}: expected route_endpoint=web.read.target, got {route_endpoint!r}")
                    if tool_status != "completed":
                        errors.append(f"{label}: expected navigation_read.tool_status=completed, got {tool_status!r}")
                    if visual_fallback_used:
                        errors.append(f"{label}: visual fallback should not be used for direct URL read")
                    if model != "browser_fetch":
                        errors.append(f"{label}: expected model=browser_fetch fast digest, got {model!r}")
                    if dt > 30.0:
                        errors.append(f"{label}: expected <=30s after fast URL fetch fix, got {dt:.1f}s")
                print(
                    f"OK  {label} {dt:.1f}s | surface={data.get('action_surface')!r} "
                    f"intent={str(data.get('intent') or '')[:48]!r} content_len={len(content)}"
                )
                tr = data.get("turn_routing")
                if isinstance(tr, dict):
                    miss = tr.get("web_navigation_miss_reason") or tr.get("office_handler_miss_reason")
                    if miss:
                        print(f"     routing note: {miss}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{label}: {exc}\n{traceback.format_exc()}")
                print(f"FAIL {label}: {exc}")

    if errors:
        print("\n--- ERRORS ---")
        for e in errors:
            print(e)
        return 1
    print("\nAll tiers completed without failures.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
