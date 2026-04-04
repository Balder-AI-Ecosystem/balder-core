import asyncio
import json
from datetime import datetime, timezone

from ecosystem.config.settings import get_settings


_callbacks = []


def register_callback(callback_func):
    _callbacks.append(callback_func)


def emit_event(kind: str, payload: dict) -> None:
    settings = get_settings()
    event = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "kind": kind,
        "payload": payload,
    }
    
    # Broadcast to registered callbacks (e.g. API WebSocket)
    for cb in _callbacks:
        if asyncio.iscoroutinefunction(cb):
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(cb(event))
            except RuntimeError:
                # No running event loop in this thread, schedule threadsafe if main event loop exists
                try:
                    asyncio.run(cb(event))
                except Exception:
                    pass
        else:
            cb(event)

    log_path = settings.logs_dir / "events.jsonl"
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
