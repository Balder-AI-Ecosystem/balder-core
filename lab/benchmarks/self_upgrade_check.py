import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_readable_model_error_message() -> int:
    from ecosystem.runtime.orchestrator import _format_model_error

    message = _format_model_error(RuntimeError("model down"))
    required = "JARVIS chua nhan duoc phan hoi on dinh tu model cuc bo. Chi tiet: model down"
    if "Local model request failed or is still loading." not in message:
        raise AssertionError("Missing the expected English lead-in for the local-model error message.")
    if required not in message:
        raise AssertionError("The local-model error message is not normalized to the expected ASCII-safe output.")
    if any(ord(ch) > 127 for ch in message):
        raise AssertionError("The local-model error message still contains non-ASCII characters.")
    return 0


def check_readable_language_hint_prompt() -> int:
    from ecosystem.runtime.orchestrator import _build_system_prompt

    prompt = _build_system_prompt("chat", "")
    required = "IMPORTANT: Always answer in Vietnamese (Tieng Viet) unless the user explicitly asks for another language."
    if required not in prompt:
        raise AssertionError("The language hint prompt is not normalized to the expected ASCII-safe output.")
    if any(ord(ch) > 127 for ch in prompt):
        raise AssertionError("The language hint prompt still contains non-ASCII characters.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a dedicated self-upgrade validation scenario.")
    parser.add_argument("--scenario", required=True, choices=["readable_model_error_message", "readable_language_hint_prompt"])
    args = parser.parse_args()

    if args.scenario == "readable_model_error_message":
        return check_readable_model_error_message()
    return check_readable_language_hint_prompt()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
