"""Fetch Telegram updates and print discovered chat ids.

Usage:
  python scripts/get_telegram_chat_id.py

Reads AUTOBOT_TELEGRAM_BOT_TOKEN from environment or .env.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import dotenv_values, load_dotenv

    load_dotenv(ROOT / ".env", override=True)
except ImportError:
    pass


def _read_token() -> str:
    token = str(os.getenv("AUTOBOT_TELEGRAM_BOT_TOKEN", "") or "").strip()
    if token:
        return token
    env_path = ROOT / ".env"
    if env_path.exists():
        try:
            payload = dotenv_values(env_path)
        except Exception:  # noqa: BLE001
            payload = {}
        for key, value in payload.items():
            normalized_key = str(key or "").lstrip("\ufeff").strip()
            if normalized_key == "AUTOBOT_TELEGRAM_BOT_TOKEN":
                return str(value or "").strip()
    return ""


def _read_updates(token: str) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{quote(token, safe=':_-')}/getUpdates"
    with urlopen(url, timeout=20) as response:  # noqa: S310
        payload = response.read().decode("utf-8")
    return json.loads(payload)


def _extract_chats(payload: dict[str, Any]) -> list[dict[str, Any]]:
    results = list(payload.get("result") or [])
    chats: dict[str, dict[str, Any]] = {}
    for item in results:
        message = item.get("message") or item.get("edited_message") or item.get("channel_post") or {}
        chat = message.get("chat") or {}
        chat_id = str(chat.get("id") or "").strip()
        if not chat_id:
            continue
        chats[chat_id] = {
            "chat_id": chat_id,
            "type": str(chat.get("type") or "unknown"),
            "title": str(chat.get("title") or "").strip(),
            "username": str(chat.get("username") or "").strip(),
            "first_name": str(chat.get("first_name") or "").strip(),
            "last_name": str(chat.get("last_name") or "").strip(),
        }
    return list(chats.values())


def main() -> int:
    token = _read_token()
    if not token:
        print("AUTOBOT_TELEGRAM_BOT_TOKEN is missing.")
        print("Set it in .env or environment, then run this script again.")
        return 2

    try:
        payload = _read_updates(token)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace") if hasattr(exc, "read") else str(exc)
        print(f"Telegram getUpdates failed with HTTP {exc.code}: {detail}")
        return 1
    except URLError as exc:
        print(f"Telegram getUpdates failed: {exc.reason}")
        return 1
    except Exception as exc:  # noqa: BLE001
        print(f"Telegram getUpdates failed: {exc}")
        return 1

    if not bool(payload.get("ok")):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1

    chats = _extract_chats(payload)
    if not chats:
        print("No chat_id found yet.")
        print("Open Telegram on your phone, send a message to the bot, then run this script again.")
        return 3

    print("Discovered Telegram chats:")
    for chat in chats:
        label = chat["title"] or " ".join(part for part in [chat["first_name"], chat["last_name"]] if part).strip() or chat["username"] or "unknown"
        print(f"- chat_id={chat['chat_id']} | type={chat['type']} | label={label}")

    private_ids = [chat["chat_id"] for chat in chats if chat["type"] == "private"]
    if private_ids:
        print("\nSuggested AUTOBOT_TELEGRAM_ALLOWED_CHAT_IDS value:")
        print(",".join(private_ids))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())