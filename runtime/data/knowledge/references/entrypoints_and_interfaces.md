# Entrypoints And Interfaces
## Tags: [entrypoint, cli, api, interface, runtime]
## Source: local_repo
## Date: 2026-04-04

## Summary
Primary entrypoints and user-facing interfaces for the local autonomous AI ecosystem.

## Key Concepts
- `main.py` launches the CLI through `apps/cli.py`.
- `apps/cli.py` runs startup preflight, optional model warmup, and the interactive loop.
- `apps/api.py` exposes `/health`, `/chat`, `/knowledge/status`, and `/knowledge/search`.
- Both CLI and API send user requests to `ecosystem/runtime/orchestrator.py`.

## Applications
- Use this reference when the task involves startup flow, user entrypoints, or API surface behavior.
- Use this reference when deciding whether a change affects CLI, API, or both.
