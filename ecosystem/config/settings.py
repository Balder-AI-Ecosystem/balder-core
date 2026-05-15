import json
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from dotenv import dotenv_values, load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT_DIR / "config"

load_dotenv(ROOT_DIR / ".env", override=True)


def _normalize_dotenv_keys(path: Path) -> None:
    if not path.exists():
        return
    try:
        payload = dotenv_values(path)
    except Exception:  # noqa: BLE001
        return
    for raw_key, raw_value in payload.items():
        key = str(raw_key or "").lstrip("\ufeff").strip()
        if not key:
            continue
        value = "" if raw_value is None else str(raw_value)
        os.environ[key] = value


_normalize_dotenv_keys(ROOT_DIR / ".env")
RUNTIME_DIR = Path(os.getenv("AUTOBOT_RUNTIME_DIR", str(ROOT_DIR / "runtime"))).resolve()


def _setup_config_path() -> Path:
    raw = str(os.getenv("AUTOBOT_SETUP_CONFIG_PATH", "") or "").strip()
    if raw:
        path = Path(raw).expanduser()
        return path if path.is_absolute() else (ROOT_DIR / path).resolve()
    return CONFIG_DIR / "javis_setup.json"


def _read_json(path: Path, default: dict[str, Any]) -> dict[str, Any]:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def get_setup_config() -> dict[str, Any]:
    payload = _read_json(_setup_config_path(), {})
    return payload if isinstance(payload, dict) else {}


def _deep_merge(base: dict[str, Any], override: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(override, Mapping):
        return dict(base)
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), dict):
            merged[str(key)] = _deep_merge(dict(merged[key]), value)
        else:
            merged[str(key)] = value
    return merged


def _nested_mapping(payload: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    current: Any = payload
    for key in keys:
        if not isinstance(current, Mapping):
            return {}
        current = current.get(key)
    return dict(current) if isinstance(current, Mapping) else {}


def _nested_value(payload: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = payload
    for key in keys:
        if not isinstance(current, Mapping):
            return default
        current = current.get(key)
    return current if current is not None else default


def _parse_ollama_model_options(raw: Any) -> dict[str, dict[str, Any]]:
    """Per-model /api/generate options (Ollama Modelfile-compatible keys)."""
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for model_name, opts in raw.items():
        if not isinstance(opts, Mapping):
            continue
        cleaned: dict[str, Any] = {}
        for ok, ov in opts.items():
            if ov is None:
                continue
            cleaned[str(ok)] = ov
        if cleaned:
            out[str(model_name)] = cleaned
    return out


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
    plugins_dir: Path
    ollama_url: str
    intent_model: str
    reasoning_model: str
    reasoning_model_fallback: str
    fast_model: str
    coder_model: str
    coder_model_fallback: str
    execution_enabled: bool
    max_context_files: int
    model_num_ctx: int
    ollama_model_options: dict[str, dict[str, Any]]
    ollama_connect_timeout: float
    ollama_health_timeout: float
    ollama_warmup_timeout: int
    ollama_generation_timeout: int
    model_keep_alive: str
    lab_max_iterations: int
    lab_sandbox_mode: str
    lab_docker_image: str
    scheduler_idle_minutes: int
    watchdog_interval_seconds: int
    autonomy_stuck_minutes: int
    service_host: str
    service_port: int
    service_restart_delay_seconds: int
    service_unhealthy_grace_cycles: int
    service_bootstrap_enabled: bool
    service_bootstrap_wait_seconds: int
    service_bootstrap_poll_seconds: int
    service_bootstrap_attempt_start_docker_desktop: bool
    service_task_name: str
    service_recovery_task_name: str
    service_recovery_interval_minutes: int
    service_recovery_start_grace_seconds: int
    runtime_timezone: str
    autonomy_maintenance_window_enabled: bool
    autonomy_maintenance_start_hour_local: int
    autonomy_maintenance_end_hour_local: int
    autonomy_min_trigger_interval_minutes: int
    autonomy_blocked_backoff_minutes: int
    autonomy_failed_backoff_minutes: int
    autonomy_interrupted_backoff_minutes: int
    autonomy_daily_summary_hour_local: int
    autonomy_weekly_audit_day_local: str
    autonomy_weekly_audit_hour_local: int
    soak_probe_count: int
    soak_probe_interval_seconds: float
    soak_probe_latency_threshold_seconds: float
    soak_campaign_rounds: int
    soak_campaign_interval_minutes: int
    soak_campaign_probe_count: int
    soak_proveout_required_campaigns: int
    soak_proveout_required_hours: float
    soak_proveout_freshness_hours: int
    soak_proveout_max_non_pass_campaigns: int
    soak_proveout_max_gap_hours: float
    promotion_canary_observation_runs: int
    watchdog_research_queue_warn_size: int
    watchdog_source_stale_hours: int
    research_source_ids: tuple[str, ...]
    research_max_items_per_source: int
    research_timeout_seconds: int
    research_trust_env_proxy: bool
    autonomy_enabled: bool


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    setup_cfg = get_setup_config()
    llm_setup_cfg = _nested_mapping(setup_cfg, "llm")
    model_cfg = _read_json(
        CONFIG_DIR / "models.json",
        {
            "roles": {
                "intent_router": "gemma4:26b-moe-iq3xs",
                "planner_reasoner": "gemma4:26b-moe-iq3xs",
                "fast_responder": "gemma4:26b-moe-iq3xs",
                "coder": "qwen2.5-coder:14b",
                "critic": "gemma4:26b-moe-iq3xs",
                "judge": "gemma4:26b-moe-iq3xs",
                "research_synthesizer": "gemma4:26b-moe-iq3xs",
                "signal_triager": "gemma4:26b-moe-iq3xs",
                "eval_grader": "gemma4:26b-moe-iq3xs",
                "memory_manager": "gemma4:26b-moe-iq3xs",
                "vision_analyst": "gemma4:e2b",
                "vision_reasoner": "gemma4:e2b",
            },
        },
    )
    model_cfg = _deep_merge(model_cfg, {"roles": _nested_mapping(llm_setup_cfg, "roles")})
    role_cfg = model_cfg.get("roles", {}) if isinstance(model_cfg.get("roles"), dict) else {}
    runtime_cfg = _read_json(
        CONFIG_DIR / "runtime.json",
        {
            "execution_enabled": False,
            "max_context_files": 4,
            "model_num_ctx": 4096,
            "ollama_model_options": {},
            "ollama_connect_timeout": 2.0,
            "ollama_health_timeout": 2.0,
            "ollama_warmup_timeout": 30,
            "ollama_generation_timeout": 180,
            "model_keep_alive": "30m",
            "lab_max_iterations": 10,
            "lab_sandbox_mode": "subprocess",
            "lab_docker_image": "jarvis-lab:latest",
            "scheduler_idle_minutes": 5,
            "watchdog_interval_seconds": 60,
            "autonomy_stuck_minutes": 20,
            "service_host": "0.0.0.0",
            "service_port": 8002,
            "service_restart_delay_seconds": 5,
            "service_unhealthy_grace_cycles": 3,
            "service_bootstrap": {
                "enabled": True,
                "wait_seconds": 45,
                "poll_seconds": 3,
                "attempt_start_docker_desktop": True,
            },
            "service_task_name": "JARVIS Runtime Stack",
            "service_recovery_task_name": "JARVIS Runtime Recovery",
            "service_recovery_interval_minutes": 5,
            "service_recovery_start_grace_seconds": 20,
            "autonomy_policy": {
                "timezone": "Asia/Bangkok",
                "maintenance_window": {
                    "enabled": True,
                    "start_hour_local": 1,
                    "end_hour_local": 5,
                },
                "min_trigger_interval_minutes": 20,
                "blocked_backoff_minutes": 15,
                "failed_backoff_minutes": 30,
                "interrupted_backoff_minutes": 20,
                "daily_summary_hour_local": 7,
                "weekly_audit_day_local": "SUN",
                "weekly_audit_hour_local": 8,
            },
            "soak_policy": {
                "probe_count": 3,
                "probe_interval_seconds": 1.0,
                "probe_latency_threshold_seconds": 45.0,
                "campaign_rounds": 6,
                "campaign_interval_minutes": 10,
                "campaign_probe_count": 2,
                "proveout_required_campaigns": 4,
                "proveout_required_hours": 4.0,
                "proveout_freshness_hours": 12,
                "proveout_max_non_pass_campaigns": 0,
                "proveout_max_gap_hours": 2.0,
            },
            "promotion_policy": {
                "canary_observation_runs": 2,
            },
            "watchdog_policy": {
                "research_queue_warn_size": 12,
                "source_stale_hours": 24,
            },
            "research_sources": {
                "enabled_source_ids": [
                    "arxiv",
                    "openai_news",
                    "anthropic_research",
                    "google_developers",
                    "deepmind",
                    "meta_ai",
                    "huggingface_blog",
                    "mcp",
                    "vllm",
                    "ollama",
                    "nvidia",
                ],
                "max_items_per_source": 3,
                "timeout_seconds": 12,
                "trust_env_proxy": False,
            },
            "autonomy_enabled": True,
        },
    )
    runtime_cfg = _deep_merge(
        runtime_cfg,
        {
            "model_num_ctx": _nested_value(llm_setup_cfg, "num_ctx", default=runtime_cfg.get("model_num_ctx")),
            "ollama_generation_timeout": _nested_value(
                llm_setup_cfg,
                "generation_timeout_seconds",
                default=runtime_cfg.get("ollama_generation_timeout"),
            ),
            "model_keep_alive": _nested_value(
                llm_setup_cfg,
                "keep_alive",
                default=runtime_cfg.get("model_keep_alive"),
            ),
            "service_host": _nested_value(setup_cfg, "api", "host", default=runtime_cfg.get("service_host")),
            "service_port": _nested_value(setup_cfg, "api", "port", default=runtime_cfg.get("service_port")),
        },
    )
    research_cfg = runtime_cfg.get("research_sources", {}) if isinstance(runtime_cfg.get("research_sources"), dict) else {}
    promotion_cfg = runtime_cfg.get("promotion_policy", {}) if isinstance(runtime_cfg.get("promotion_policy"), dict) else {}
    watchdog_cfg = runtime_cfg.get("watchdog_policy", {}) if isinstance(runtime_cfg.get("watchdog_policy"), dict) else {}
    autonomy_cfg = runtime_cfg.get("autonomy_policy", {}) if isinstance(runtime_cfg.get("autonomy_policy"), dict) else {}
    soak_cfg = runtime_cfg.get("soak_policy", {}) if isinstance(runtime_cfg.get("soak_policy"), dict) else {}
    service_bootstrap_cfg = (
        runtime_cfg.get("service_bootstrap", {})
        if isinstance(runtime_cfg.get("service_bootstrap"), dict)
        else {}
    )
    maintenance_cfg = (
        autonomy_cfg.get("maintenance_window", {})
        if isinstance(autonomy_cfg.get("maintenance_window"), dict)
        else {}
    )

    runtime_dir = RUNTIME_DIR
    knowledge_dir = runtime_dir / "data" / "knowledge"
    external_brain_dir = runtime_dir / "data" / "external_brain"
    logs_dir = runtime_dir / "logs"
    outputs_dir = runtime_dir / "outputs"
    state_dir = runtime_dir / "state"
    tmp_dir = runtime_dir / "tmp"
    plugins_dir = runtime_dir / "plugins"

    for path in (knowledge_dir, external_brain_dir, logs_dir, outputs_dir, state_dir, tmp_dir, plugins_dir):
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
        plugins_dir=plugins_dir,
        ollama_url=os.getenv(
            "AUTOBOT_OLLAMA_URL",
            str(llm_setup_cfg.get("ollama_url") or "http://127.0.0.1:11434/api/generate"),
        ),
        intent_model=os.getenv(
            "AUTOBOT_MODEL_INTENT",
            str(role_cfg.get("intent_router") or model_cfg.get("intent_model") or "gemma4:26b-moe-iq3xs"),
        ),
        reasoning_model=os.getenv(
            "AUTOBOT_MODEL_REASONING",
            str(role_cfg.get("planner_reasoner") or model_cfg.get("reasoning_model") or "gemma4:26b-moe-iq3xs"),
        ),
        reasoning_model_fallback=os.getenv(
            "AUTOBOT_MODEL_REASONING_FALLBACK",
            str(role_cfg.get("planner_reasoner_fallback") or "gemma4:26b-moe-iq3xs"),
        ),
        fast_model=os.getenv(
            "AUTOBOT_MODEL_FAST",
            str(role_cfg.get("fast_responder") or model_cfg.get("fast_model") or "gemma4:26b-moe-iq3xs"),
        ),
        coder_model=os.getenv(
            "AUTOBOT_MODEL_CODER",
            str(role_cfg.get("coder") or model_cfg.get("coder_model") or "qwen2.5-coder:14b"),
        ),
        coder_model_fallback=os.getenv(
            "AUTOBOT_MODEL_CODER_FALLBACK",
            str(role_cfg.get("coder_fallback") or "gemma4:26b-moe-iq3xs"),
        ),
        execution_enabled=bool(runtime_cfg["execution_enabled"]),
        max_context_files=int(runtime_cfg["max_context_files"]),
        model_num_ctx=int(os.getenv("AUTOBOT_OLLAMA_NUM_CTX", runtime_cfg["model_num_ctx"])),
        ollama_model_options=_parse_ollama_model_options(runtime_cfg.get("ollama_model_options")),
        ollama_connect_timeout=float(runtime_cfg["ollama_connect_timeout"]),
        ollama_health_timeout=float(runtime_cfg["ollama_health_timeout"]),
        ollama_warmup_timeout=int(runtime_cfg["ollama_warmup_timeout"]),
        ollama_generation_timeout=int(
            os.getenv("AUTOBOT_OLLAMA_GENERATION_TIMEOUT", runtime_cfg["ollama_generation_timeout"])
        ),
        model_keep_alive=str(runtime_cfg["model_keep_alive"]),
        lab_max_iterations=int(runtime_cfg["lab_max_iterations"]),
        lab_sandbox_mode=str(runtime_cfg["lab_sandbox_mode"]),
        lab_docker_image=str(runtime_cfg["lab_docker_image"]),
        scheduler_idle_minutes=int(runtime_cfg.get("scheduler_idle_minutes", 5)),
        watchdog_interval_seconds=int(runtime_cfg.get("watchdog_interval_seconds", 60)),
        autonomy_stuck_minutes=int(runtime_cfg.get("autonomy_stuck_minutes", 20)),
        service_host=str(runtime_cfg.get("service_host", "0.0.0.0")),
        service_port=int(runtime_cfg.get("service_port", 8002)),
        service_restart_delay_seconds=int(runtime_cfg.get("service_restart_delay_seconds", 5)),
        service_unhealthy_grace_cycles=int(runtime_cfg.get("service_unhealthy_grace_cycles", 3)),
        service_bootstrap_enabled=bool(service_bootstrap_cfg.get("enabled", True)),
        service_bootstrap_wait_seconds=int(service_bootstrap_cfg.get("wait_seconds", 45)),
        service_bootstrap_poll_seconds=int(service_bootstrap_cfg.get("poll_seconds", 3)),
        service_bootstrap_attempt_start_docker_desktop=bool(
            service_bootstrap_cfg.get("attempt_start_docker_desktop", True)
        ),
        service_task_name=str(runtime_cfg.get("service_task_name", "JARVIS Runtime Stack")),
        service_recovery_task_name=str(runtime_cfg.get("service_recovery_task_name", "JARVIS Runtime Recovery")),
        service_recovery_interval_minutes=int(runtime_cfg.get("service_recovery_interval_minutes", 5)),
        service_recovery_start_grace_seconds=int(runtime_cfg.get("service_recovery_start_grace_seconds", 20)),
        runtime_timezone=str(autonomy_cfg.get("timezone", os.getenv("AUTOBOT_TIMEZONE", "UTC"))),
        autonomy_maintenance_window_enabled=bool(maintenance_cfg.get("enabled", True)),
        autonomy_maintenance_start_hour_local=int(maintenance_cfg.get("start_hour_local", 1)),
        autonomy_maintenance_end_hour_local=int(maintenance_cfg.get("end_hour_local", 5)),
        autonomy_min_trigger_interval_minutes=int(autonomy_cfg.get("min_trigger_interval_minutes", 20)),
        autonomy_blocked_backoff_minutes=int(autonomy_cfg.get("blocked_backoff_minutes", 15)),
        autonomy_failed_backoff_minutes=int(autonomy_cfg.get("failed_backoff_minutes", 30)),
        autonomy_interrupted_backoff_minutes=int(autonomy_cfg.get("interrupted_backoff_minutes", 20)),
        autonomy_daily_summary_hour_local=int(autonomy_cfg.get("daily_summary_hour_local", 7)),
        autonomy_weekly_audit_day_local=str(autonomy_cfg.get("weekly_audit_day_local", "SUN")),
        autonomy_weekly_audit_hour_local=int(autonomy_cfg.get("weekly_audit_hour_local", 8)),
        soak_probe_count=int(soak_cfg.get("probe_count", 3)),
        soak_probe_interval_seconds=float(soak_cfg.get("probe_interval_seconds", 1.0)),
        soak_probe_latency_threshold_seconds=float(soak_cfg.get("probe_latency_threshold_seconds", 45.0)),
        soak_campaign_rounds=int(soak_cfg.get("campaign_rounds", 6)),
        soak_campaign_interval_minutes=int(soak_cfg.get("campaign_interval_minutes", 10)),
        soak_campaign_probe_count=int(soak_cfg.get("campaign_probe_count", 2)),
        soak_proveout_required_campaigns=int(soak_cfg.get("proveout_required_campaigns", 4)),
        soak_proveout_required_hours=float(soak_cfg.get("proveout_required_hours", 4.0)),
        soak_proveout_freshness_hours=int(soak_cfg.get("proveout_freshness_hours", 12)),
        soak_proveout_max_non_pass_campaigns=int(soak_cfg.get("proveout_max_non_pass_campaigns", 0)),
        soak_proveout_max_gap_hours=float(soak_cfg.get("proveout_max_gap_hours", 2.0)),
        promotion_canary_observation_runs=int(promotion_cfg.get("canary_observation_runs", 2)),
        watchdog_research_queue_warn_size=int(watchdog_cfg.get("research_queue_warn_size", 12)),
        watchdog_source_stale_hours=int(watchdog_cfg.get("source_stale_hours", 24)),
        research_source_ids=tuple(str(item) for item in research_cfg.get("enabled_source_ids", [])),
        research_max_items_per_source=int(research_cfg.get("max_items_per_source", 3)),
        research_timeout_seconds=int(research_cfg.get("timeout_seconds", 12)),
        research_trust_env_proxy=bool(research_cfg.get("trust_env_proxy", False)),
        autonomy_enabled=bool(os.getenv("AUTOBOT_AUTONOMY_ENABLED", runtime_cfg.get("autonomy_enabled", True))),
    )
