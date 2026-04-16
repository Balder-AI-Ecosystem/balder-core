from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ecosystem.config.settings import CONFIG_DIR, get_settings


@dataclass
class ContextBudget:
    task_class: str
    num_ctx: int
    retrieval_slots: int
    response_tokens: int


class ContextBudgetManager:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.settings = settings
        self.state_dir = state_dir or settings.state_dir

    def build(self) -> tuple[list[ContextBudget], str]:
        runtime_cfg = self._read_json(CONFIG_DIR / "runtime.json")
        configured = runtime_cfg.get("context_budgets", {}) if isinstance(runtime_cfg.get("context_budgets"), dict) else {}
        budgets = [
            ContextBudget("chat", int(configured.get("chat", min(self.settings.model_num_ctx, 4096))), min(2, self.settings.max_context_files), 768),
            ContextBudget("plan", int(configured.get("plan", min(self.settings.model_num_ctx, 8192))), self.settings.max_context_files, 1024),
            ContextBudget("research", int(configured.get("research", min(self.settings.model_num_ctx, 16384))), self.settings.max_context_files, 1400),
            ContextBudget("autonomy", int(configured.get("autonomy", min(self.settings.model_num_ctx, 12288))), self.settings.max_context_files, 1200),
            ContextBudget("evaluation", int(configured.get("evaluation", min(self.settings.model_num_ctx, 8192))), min(3, self.settings.max_context_files), 900),
        ]
        path = self.state_dir / "context_budgets.json"
        path.write_text(json.dumps({"items": [asdict(item) for item in budgets]}, ensure_ascii=False, indent=2), encoding="utf-8")
        return budgets, str(path)

    def _read_json(self, path: Path) -> dict:
        if not path.exists():
            return {}
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
