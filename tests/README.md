# JARVIS Test Strategy

This test tree follows the current architecture in `docs/architecture/ARCHITECTURE.md`.

Do not keep or patch tests for removed architecture roots just to make the full suite pass. If a test no longer maps to a live boundary, skill, or workflow, delete it or rewrite it as a small contract test against the current source of truth.

## Gates

- Quick gate: architecture import policy, runtime API smoke, cheap contract tests.
- Skill gate: one domain or skill at a time, such as office, desktop/web, memory, connectors, or service skills.
- Workflow gate: end-to-end behavior for chat routing, autonomy lifecycle, workflow engine, promotion, or self-upgrade.
- Heavy gate: benchmarks, soak, readiness, and promotion checks. Run these only when validating that specific workflow.

Recommended commands:

- `python scripts/run_architecture_gate.py --collect-only`
- `python scripts/run_surface_gate.py`
- `python scripts/run_workflow_gate.py`
- `python scripts/run_surface_gate.py --full`
- `python scripts/run_workflow_gate.py --full`

## Test Shape

New tests should be small and explicit:

- Name the boundary or workflow under test.
- Use current imports: `ecosystem.domains`, `ecosystem.kernel`, `ecosystem.intelligence`, `ecosystem.governance_layer`, `ecosystem.evaluation_layer`, `ecosystem.skills`, or `ecosystem.runtime`.
- Assert the observable contract: route decision, control gate result, execution result, verification status, audit/event output, or runtime payload.
- Avoid giant tests that cross many domains unless they are clearly marked as workflow or heavy gate tests.

## Folder Layout

The tree is now grouped by live repo boundaries instead of keeping everything
flat at `tests/`.

- `tests/architecture/`
- `tests/autonomy/`
- `tests/benchmarks/`
- `tests/browser_agent/`
- `tests/connectors/`
- `tests/desktop_control/`
- `tests/governance/`
- `tests/intelligence/`
- `tests/kernel/`
- `tests/memory/`
- `tests/office/`
- `tests/observability/`
- `tests/research/`
- `tests/routing/`
- `tests/runtime/`
- `tests/skills/`
- `tests/system/`

Root `tests/` should stay light:

- `conftest.py`
- `README.md`

If a new test clearly belongs to one boundary, put it in that folder instead of
adding another root-level `test_*.py`.

## Legacy Cleanup Rule

Delete tombstone tests, discarded experiments, and tests for modules that were intentionally moved or removed. Prefer a new small test for the current skill/workflow over adapting an old test through compatibility imports.
