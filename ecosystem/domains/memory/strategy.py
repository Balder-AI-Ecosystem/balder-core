import json
from pathlib import Path
from typing import Dict, Any

class StrategyMemory:
    """Strategy Memory stores patterns of success and failure from experiments."""
    def __init__(self, storage_path: Path):
        self.storage_path = storage_path
        self.patterns: Dict[str, Any] = self._load()

    def _load(self):
        if self.storage_path.exists():
            with self.storage_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        return {"patterns": []}

    def save(self):
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        with self.storage_path.open("w", encoding="utf-8") as f:
            json.dump(self.patterns, f, ensure_ascii=False, indent=2)

    def learn_from_result(self, hypothesis: str, success: bool, reason: str):
        # Update strategy patterns based on success or failure reasons
        for p in self.patterns["patterns"]:
            if p["pattern"] == hypothesis:
                p["count"] += 1
                if success:
                    p["success"] += 1
                p["last_reason"] = reason
                self.save()
                return
        
        self.patterns["patterns"].append({
            "pattern": hypothesis,
            "success": 1 if success else 0,
            "count": 1,
            "last_reason": reason
        })
        self.save()
