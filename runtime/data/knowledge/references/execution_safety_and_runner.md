# Execution Safety And Runner
## Tags: [execution, shell, safety, runner]
## Source: local_repo
## Date: 2026-04-04

## Summary
Execution uses a minimal safety gate before shell commands run. The current implementation is intentionally simple and should be treated as a runtime guard, not a full policy engine.

## Key Concepts
- `ecosystem/execution/safety.py` blocks destructive command patterns such as `rm`, `del`, `Remove-Item`, `format`, `shutdown`, `diskpart`, and `git reset --hard`.
- `ecosystem/execution/runner.py` checks `is_command_safe()` before calling `subprocess.run(...)`.
- If the command is blocked, the runner returns `ok=False` and `stderr="Blocked by minimal safety gate."`

## Applications
- Use this reference when the task involves shell execution.
- Do not bypass the safety gate unless the caller explicitly allows dangerous execution in a controlled path.
