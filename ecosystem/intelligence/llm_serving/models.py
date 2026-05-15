import json

from ecosystem.config.settings import CONFIG_DIR, get_settings


def _read_model_config() -> dict:
    path = CONFIG_DIR / "models.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def get_model_roles() -> dict[str, str]:
    settings = get_settings()
    config = _read_model_config()
    role_cfg = config.get("roles", {}) if isinstance(config.get("roles"), dict) else {}
    roles = {
        "intent": settings.intent_model,
        "reasoning": settings.reasoning_model,
        "fast": settings.fast_model,
        "coder": settings.coder_model,
    }
    expanded = {
        "intent_router": role_cfg.get("intent_router", roles["intent"]),
        "planner_reasoner": role_cfg.get("planner_reasoner", roles["reasoning"]),
        "fast_responder": role_cfg.get("fast_responder", roles["fast"]),
        "coder": role_cfg.get("coder", roles["coder"]),
        "critic": role_cfg.get("critic", roles["reasoning"]),
        "judge": role_cfg.get("judge", roles["reasoning"]),
        "research_synthesizer": role_cfg.get("research_synthesizer", roles["reasoning"]),
        "signal_triager": role_cfg.get("signal_triager", roles["fast"]),
        "memory_manager": role_cfg.get("memory_manager", roles["fast"]),
        "eval_grader": role_cfg.get("eval_grader", roles["reasoning"]),
        "vision_analyst": role_cfg.get("vision_analyst", roles["fast"]),
        "vision_reasoner": role_cfg.get("vision_reasoner", role_cfg.get("vision_analyst", roles["fast"])),
        "vision_deep": role_cfg.get("vision_deep", roles["reasoning"]),
    }
    roles.update({key: str(value) for key, value in expanded.items() if value})
    return roles
