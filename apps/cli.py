import asyncio

from ecosystem.llm.client import LLMClient
from ecosystem.llm.models import get_model_roles
from ecosystem.runtime.orchestrator import run_turn


async def _preflight() -> None:
    client = LLMClient()
    if not await asyncio.to_thread(client.server_available):
        print("LLM server unavailable at startup. The first request may fail fast until Ollama is ready.")
        return

    running = await asyncio.to_thread(client.list_running_models)
    warm_targets = []
    for model in {get_model_roles()["intent"], get_model_roles()["fast"]}:
        if model and model not in running:
            warm_targets.append(model)

    for model in warm_targets:
        print(f"Loading local model: {model} ...")
        ready = await asyncio.to_thread(client.warmup_model, model)
        if ready:
            print(f"Model ready: {model}")
        else:
            print(f"Model warmup failed: {model}")


async def _loop() -> None:
    print("=" * 64)
    print("AUTONOMOUS AI ECOSYSTEM + LAB")
    print("Mode: local-first, Gemma 4 E2B + E4B")
    print("Type 'exit' to quit.")
    print("=" * 64)
    await _preflight()

    while True:
        try:
            message = await asyncio.to_thread(input, "\nYou: ")
        except (EOFError, KeyboardInterrupt):
            print("\nStopping.")
            return

        message = message.strip()
        if not message:
            continue
        if message.lower() in {"exit", "quit", "stop"}:
            print("Stopping.")
            return

        print("Processing...")
        try:
            result = await run_turn(message)
        except Exception as exc:
            print(f"\nAssistant error: {type(exc).__name__}: {exc}")
            continue
        print(f"\nAssistant: {result['content']}")


def run() -> None:
    asyncio.run(_loop())
