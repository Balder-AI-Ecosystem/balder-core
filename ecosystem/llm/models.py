from ecosystem.config.settings import get_settings


def get_model_roles() -> dict[str, str]:
    settings = get_settings()
    return {
        "intent": settings.intent_model,
        "reasoning": settings.reasoning_model,
        "fast": settings.fast_model,
    }
