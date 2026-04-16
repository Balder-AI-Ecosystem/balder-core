import json
import re
from pathlib import Path
from typing import Any, Dict, List

class ChatHistory:
    def __init__(self, storage_path: Path):
        self.storage_path = storage_path
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache = self._load()

    def _load(self) -> List[Dict[str, Any]]:
        if self.storage_path.exists():
            try:
                with open(self.storage_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if not isinstance(data, list):
                    return []
                normalized: List[Dict[str, Any]] = []
                for item in data:
                    if not isinstance(item, dict):
                        continue
                    role = item.get("role")
                    content = item.get("content")
                    if not isinstance(role, str) or not isinstance(content, str):
                        continue
                    entry: Dict[str, Any] = {"role": role, "content": content}
                    meta = item.get("meta")
                    if isinstance(meta, dict) and meta:
                        entry["meta"] = meta
                    normalized.append(entry)
                return normalized
            except:
                return []
        return []

    def save(self, role: str, message: str, meta: Dict[str, Any] | None = None):
        entry: Dict[str, Any] = {"role": role, "content": message}
        if isinstance(meta, dict) and meta:
            entry["meta"] = meta
        self._cache.append(entry)
        # Keep last 20 messages to save context space/IO
        self._cache = self._cache[-20:]
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(self._cache, f, ensure_ascii=False, indent=2)

    def get_recent(self, limit: int = 5) -> str:
        recent = self._cache[-limit:]
        return "\n".join([f"{m['role'].upper()}: {m['content']}" for m in recent])

    def list_recent(self, limit: int | None = None) -> List[Dict[str, str]]:
        if limit is None:
            return list(self._cache)
        return list(self._cache[-max(0, limit):])

    def clear(self):
        self._cache = []
        if self.storage_path.exists():
            self.storage_path.unlink()


def chat_history_path(state_dir: Path, session_id: str | None = None) -> Path:
    session = str(session_id or "").strip()
    if not session or session == "default":
        return state_dir / "session_history.json"
    safe_session = re.sub(r"[^A-Za-z0-9_.:-]+", "_", session)[:120].strip("._-:")
    if not safe_session:
        return state_dir / "session_history.json"
    return state_dir / "chat_sessions" / f"{safe_session}.json"
