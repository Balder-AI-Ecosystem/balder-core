import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT_DIR / "config"
RUNTIME_DIR = ROOT_DIR / "runtime"

load_dotenv(ROOT_DIR / ".env")


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    runtime_dir: Path
    knowledge_dir: Path
    external_brain_dir: Path
    logs_dir: Path
    outputs_dir: Path
    state_dir: Path
    tmp_dir: Path
    ollama_url: str
    intent_model: str
    reasoning_model: str
    fast_model: str
    execution_enabled: bool
    max_context_files: int
    model_num_ctx: int
    ollama_connect_timeout: float
    ollama_health_timeout: float
    ollama_warmup_timeout: int
    ollama_generation_timeout: int
    model_keep_alive: str


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    model_cfg = _read_json(
        CONFIG_DIR / "models.json",
        {
            "intent_model": "gemma4:e2b",
            "reasoning_model": "gemma4:e4b",
            "fast_model": "gemma4:e2b",
        },
    )
    runtime_cfg = _read_json(
        CONFIG_DIR / "runtime.json",
        {
            "execution_enabled": False,
            "max_context_files": 4,
            "model_num_ctx": 4096,
            "ollama_connect_timeout": 2.0,
            "ollama_health_timeout": 2.0,
            "ollama_warmup_timeout": 30,
            "ollama_generation_timeout": 180,
            "model_keep_alive": "30m",
        },
    )

    runtime_dir = RUNTIME_DIR
    knowledge_dir = runtime_dir / "data" / "knowledge"
    external_brain_dir = runtime_dir / "data" / "external_brain"
    logs_dir = runtime_dir / "logs"
    outputs_dir = runtime_dir / "outputs"
    state_dir = runtime_dir / "state"
    tmp_dir = runtime_dir / "tmp"

    for path in (knowledge_dir, external_brain_dir, logs_dir, outputs_dir, state_dir, tmp_dir):
        path.mkdir(parents=True, exist_ok=True)

    return Settings(
        root_dir=ROOT_DIR,
        runtime_dir=runtime_dir,
        knowledge_dir=knowledge_dir,
        external_brain_dir=external_brain_dir,
        logs_dir=logs_dir,
        outputs_dir=outputs_dir,
        state_dir=state_dir,
        tmp_dir=tmp_dir,
        ollama_url=os.getenv("AUTOBOT_OLLAMA_URL", "http://localhost:11434/api/generate"),
        intent_model=os.getenv("AUTOBOT_MODEL_INTENT", model_cfg["intent_model"]),
        reasoning_model=os.getenv("AUTOBOT_MODEL_REASONING", model_cfg["reasoning_model"]),
        fast_model=os.getenv("AUTOBOT_MODEL_FAST", model_cfg["fast_model"]),
        execution_enabled=bool(runtime_cfg["execution_enabled"]),
        max_context_files=int(runtime_cfg["max_context_files"]),
        model_num_ctx=int(os.getenv("AUTOBOT_OLLAMA_NUM_CTX", runtime_cfg["model_num_ctx"])),
        ollama_connect_timeout=float(runtime_cfg["ollama_connect_timeout"]),
        ollama_health_timeout=float(runtime_cfg["ollama_health_timeout"]),
        ollama_warmup_timeout=int(runtime_cfg["ollama_warmup_timeout"]),
        ollama_generation_timeout=int(
            os.getenv("AUTOBOT_OLLAMA_GENERATION_TIMEOUT", runtime_cfg["ollama_generation_timeout"])
        ),
        model_keep_alive=str(runtime_cfg["model_keep_alive"]),
    )
