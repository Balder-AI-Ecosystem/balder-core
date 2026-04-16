from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.runtime.orchestrator import run_turn

try:  # Optional: only present after installing terminal-bench.
    from terminal_bench.agents.base_agent import AgentResult, BaseAgent
    from terminal_bench.terminal.tmux_session import TmuxSession
except Exception:  # pragma: no cover - exercised when the harness package is absent.
    TmuxSession = Any

    class BaseAgent:  # type: ignore[no-redef]
        pass

    @dataclass
    class AgentResult:  # type: ignore[no-redef]
        total_input_tokens: int = 0
        total_output_tokens: int = 0
        timestamped_markers: list[tuple[float, str]] | None = None


DEFAULT_MAX_STEPS = 8
DEFAULT_COMMAND_TIMEOUT_SEC = 180.0
DEFAULT_MODEL_TIMEOUT_SEC = 60.0

SHELL_COMMAND_START_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)*(?:"
    r"\.\/|\/|~\/|"
    r"python|python3|pip|uv|pytest|"
    r"bash|sh|cat|sed|awk|grep|find|xargs|"
    r"ls|pwd|cd|mkdir|touch|rm|cp|mv|chmod|chown|"
    r"tar|zip|unzip|curl|wget|git|docker|make|"
    r"printf|echo|test|\[|\[\[|for|while|if|"
    r"node|npm|pnpm|yarn|go|cargo|rustc|javac|java"
    r")\b",
    flags=re.IGNORECASE,
)
JSON_LIKE_COMMAND_RE = re.compile(
    r'"commands?"\s*:\s*"(?P<command>(?:\\.|[^"\\])*)"',
    flags=re.DOTALL,
)


def _read_instruction(args: argparse.Namespace) -> str:
    if args.instruction:
        return str(args.instruction)
    if args.task_file:
        return Path(args.task_file).read_text(encoding="utf-8")
    if not sys.stdin.isatty():
        return sys.stdin.read()
    return ""


def _extract_command(content: str) -> str:
    text = str(content or "").strip()
    if not text:
        return ""
    fenced = re.search(
        r"```(?P<language>[A-Za-z0-9_-]+)?\s*(?P<body>.*?)```",
        text,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if fenced:
        language = (fenced.group("language") or "").strip().lower()
        body = fenced.group("body").strip()
        if language == "json" or body.startswith("{"):
            parsed = _extract_command_from_json(body)
            return parsed or ""
        if language in {"", "bash", "sh", "shell"}:
            return body
        return ""
    json_block = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if json_block:
        parsed = _extract_command_from_json(json_block.group(0))
        if parsed:
            return parsed
    command_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("$ "):
            command_lines.append(stripped[2:])
    if command_lines:
        return "\n".join(command_lines).strip()
    return text if "\n" not in text and _looks_like_shell_command(text) else ""


def _extract_command_from_json(content: str) -> str:
    try:
        payload = json.loads(content)
        command = payload.get("command") or payload.get("commands")
        if isinstance(command, list):
            return "\n".join(str(item) for item in command if str(item).strip()).strip()
        return str(command or "").strip()
    except (AttributeError, json.JSONDecodeError, TypeError):
        fallback = JSON_LIKE_COMMAND_RE.search(str(content or ""))
        if not fallback:
            return ""
        try:
            return str(json.loads(f'"{fallback.group("command")}"')).strip()
        except json.JSONDecodeError:
            return fallback.group("command").encode("utf-8").decode("unicode_escape").strip()


def _looks_like_shell_command(content: str) -> bool:
    text = str(content or "").strip()
    if not text or _looks_done(text):
        return False
    if any(token in text for token in ("&&", "||", "|", ">", "<", ";")):
        return True
    return SHELL_COMMAND_START_RE.search(text) is not None


def _looks_done(content: str) -> bool:
    lowered = str(content or "").strip().lower()
    return lowered in {"done", "final", "task complete", "complete", "finished"} or lowered.startswith("done:")


def _capture_terminal(session: TmuxSession) -> str:
    if hasattr(session, "get_incremental_output"):
        return str(session.get_incremental_output())
    if hasattr(session, "capture_pane"):
        return str(session.capture_pane(capture_entire=True))
    return ""


def _send_terminal_command(
    session: TmuxSession,
    command: str,
    *,
    timeout_sec: float,
) -> None:
    if not command.strip():
        return
    prepared_command = _prepare_interactive_shell_command(command)
    if hasattr(session, "send_keys"):
        session.send_keys(
            ["set +H", "Enter"],
            block=True,
            max_timeout_sec=min(5.0, timeout_sec),
        )
        session.send_keys([prepared_command, "Enter"], block=True, max_timeout_sec=timeout_sec)
        return
    raise RuntimeError("Terminal-Bench session does not expose send_keys().")


def _prepare_interactive_shell_command(command: str) -> str:
    text = str(command or "").strip()
    text = re.sub(r"\s*(?:;|&&)\s*tmux\s+wait\s+-S\s+done\s*$", "", text)
    text = text.strip()
    if "\n" not in text:
        return text
    encoded = base64.b64encode((text + "\n").encode("utf-8")).decode("ascii")
    script_path = "/tmp/jarvis_terminal_bench_command.sh"
    return f"printf '%s' '{encoded}' | base64 -d > {script_path} && bash {script_path}"


def _build_harness_prompt(
    *,
    instruction: str,
    terminal_state: str,
    step: int,
    max_steps: int,
    previous_actions: list[str],
) -> str:
    history = "\n".join(f"{index + 1}. {action}" for index, action in enumerate(previous_actions)) or "none"
    return (
        "BENCHMARK_MODE: terminal_bench_task\n"
        "You are acting as the JARVIS agent inside a Terminal-Bench sandbox.\n"
        "Produce exactly one next shell command for the tmux session, or return DONE when the task is complete. "
        "Do not include prose. Prefer a fenced bash block or JSON like {\"command\":\"...\"}. "
        "Commands will be executed by the official harness adapter in the task container. "
        "Use python3 instead of python unless the terminal output proves python is installed. "
        "Before retrying installs, inspect available tools and files. For shell repair tasks, check shebangs, "
        "executable bits, CRLF line endings, relative paths, permissions, and expected artifacts. "
        "Do not repeat the same inspection command unless the terminal state changed. "
        "Run a task-specific verification command before DONE.\n\n"
        f"[TASK]\n{instruction.strip()}\n\n"
        f"[STEP]\n{step}/{max_steps}\n\n"
        f"[PREVIOUS_ACTIONS]\n{history}\n\n"
        f"[TERMINAL_STATE]\n{terminal_state[-5000:]}"
    )


async def _run_turn_with_timeout(
    prompt: str,
    *,
    session_id: str,
    timeout_sec: float,
) -> dict[str, Any]:
    return await asyncio.wait_for(run_turn(prompt, session_id=session_id), timeout=timeout_sec)


def _run_turn_sync(prompt: str, *, session_id: str, timeout_sec: float) -> dict[str, Any]:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(
            _run_turn_with_timeout(
                prompt,
                session_id=session_id,
                timeout_sec=timeout_sec,
            )
        )
    raise RuntimeError("JarvisTerminalBenchAgent.perform_task() must run outside an active event loop.")


def _agent_result(
    *,
    total_input_tokens: int = 0,
    total_output_tokens: int = 0,
    markers: list[tuple[float, str]] | None = None,
) -> AgentResult:
    try:
        return AgentResult(
            total_input_tokens=total_input_tokens,
            total_output_tokens=total_output_tokens,
            timestamped_markers=markers or [],
        )
    except TypeError:
        return AgentResult()  # type: ignore[call-arg]


class JarvisTerminalBenchAgent(BaseAgent):
    """Terminal-Bench BaseAgent-compatible adapter for JARVIS."""

    @staticmethod
    def name() -> str:
        return "jarvis"

    def __init__(
        self,
        *,
        max_steps: int = DEFAULT_MAX_STEPS,
        command_timeout_sec: float = DEFAULT_COMMAND_TIMEOUT_SEC,
        model_timeout_sec: float = DEFAULT_MODEL_TIMEOUT_SEC,
        session_id_prefix: str = "terminal-bench-jarvis",
        **kwargs: Any,
    ) -> None:
        try:
            super().__init__(**kwargs)
        except TypeError:
            super().__init__()
        self.max_steps = max(1, int(max_steps))
        self.command_timeout_sec = max(1.0, float(command_timeout_sec))
        self.model_timeout_sec = max(1.0, float(model_timeout_sec))
        self.session_id_prefix = session_id_prefix

    def perform_task(
        self,
        instruction: str,
        session: TmuxSession,
        logging_dir: Path | None = None,
    ) -> AgentResult:
        actions: list[str] = []
        markers: list[tuple[float, str]] = []
        if hasattr(self, "_render_instruction"):
            instruction = self._render_instruction(instruction)
        log_path = Path(logging_dir) / "jarvis_terminal_bench_agent.jsonl" if logging_dir else None
        if log_path:
            log_path.parent.mkdir(parents=True, exist_ok=True)

        for step in range(1, self.max_steps + 1):
            terminal_state = _capture_terminal(session)
            prompt = _build_harness_prompt(
                instruction=instruction,
                terminal_state=terminal_state,
                step=step,
                max_steps=self.max_steps,
                previous_actions=actions,
            )
            turn_error = None
            try:
                result = _run_turn_sync(
                    prompt,
                    session_id=f"{self.session_id_prefix}-{step}",
                    timeout_sec=self.model_timeout_sec,
                )
            except TimeoutError as exc:
                result = {"content": "", "error": f"{exc.__class__.__name__}: {exc}"}
                turn_error = result["error"]
            content = str((result or {}).get("content") or "")
            command = _extract_command(content)
            if log_path:
                with log_path.open("a", encoding="utf-8") as handle:
                    handle.write(
                        json.dumps(
                            {
                                "step": step,
                                "jarvis_model": (result or {}).get("model"),
                                "self_query_type": (result or {}).get("self_query_type"),
                                "content": content,
                                "command": command,
                                "error": turn_error or (result or {}).get("error"),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            if hasattr(session, "get_asciinema_timestamp"):
                markers.append((float(session.get_asciinema_timestamp()), f"jarvis_step_{step}"))
            if _looks_done(content):
                break
            if not command:
                break
            actions.append(command)
            try:
                _send_terminal_command(
                    session,
                    command,
                    timeout_sec=self.command_timeout_sec,
                )
            except TimeoutError:
                break

        return _agent_result(markers=markers)


async def _run_agent(instruction: str, *, session_id: str) -> dict[str, Any]:
    prompt = (
        "BENCHMARK_MODE: terminal_bench_task\n"
        "Terminal-Bench task adapter for JARVIS.\n"
        "Respond with the shell-oriented plan or command sequence needed for the task. "
        "Do not claim that commands were executed unless the harness explicitly executes them.\n\n"
        f"[TASK]\n{instruction.strip()}"
    )
    started = time.perf_counter()
    result = await run_turn(prompt, session_id=session_id)
    latency = round(time.perf_counter() - started, 3)
    return {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "latency_seconds": latency,
        "content": str((result or {}).get("content") or ""),
        "jarvis_model": (result or {}).get("model"),
        "self_query_type": (result or {}).get("self_query_type"),
        "raw_result": result,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Minimal JARVIS CLI bridge for Terminal-Bench-style tasks.")
    parser.add_argument("--instruction", default="")
    parser.add_argument("--task-file", type=Path)
    parser.add_argument("--session-id", default="terminal-bench-jarvis")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    instruction = _read_instruction(args)
    if not instruction.strip():
        print(json.dumps({"error": "missing instruction"}, ensure_ascii=True), file=sys.stderr)
        return 2
    payload = asyncio.run(_run_agent(instruction, session_id=args.session_id))
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
