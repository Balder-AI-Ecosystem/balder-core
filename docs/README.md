# Docs Index

This folder is organized by active module first and deferred work second.

Docs explain the system. Code, config, runtime state, logs, and tests remain the truth.

## Current product priority

The active direction is:

- office assistant workflows
- chat and voice over Telegram and Zalo
- approval-first office actions

The following lanes are currently deferred and should not drive the roadmap:

- Neural Computer
- LAB-first execution work
- dashboard/demo-first work

## Canonical read order

1. `docs/modules/office-assistant/OFFICE_ASSISTANT_IMPLEMENTATION_PLAN.md`
2. `docs/modules/office-assistant/JARVIS_CONSUMER_BUILD_PLAN.md`
3. `docs/modules/channel-gateway/CHANNEL_GATEWAY_ARCHITECTURE.md`
4. `docs/modules/channel-gateway/ZALO_INTEGRATION_PLAN.md`
5. `docs/modules/orchestrator-kernel/JARVIS_EXECUTION_MANDATE.md`
6. `docs/modules/repo-map/JARVIS_ARCHITECTURE_AUDIT.md`
7. `docs/modules/orchestrator-kernel/ORCHESTRATOR_KERNEL_ARCHITECTURE.md`
8. `docs/modules/repo-map/MODULE_REFACTOR_ROADMAP.md`
9. `docs/modules/repo-map/ARCHITECTURE.md`
10. `docs/modules/repo-map/SYSTEM_REALITY_MAP.md`
11. `docs/modules/orchestrator-kernel/RUNBOOK.md`
12. `docs/modules/observability-evals/OBSERVABILITY_STANDARD.md`
13. `docs/modules/memory-knowledge/SELF_MODEL_ARCHITECTURE_CONTRACT.md`
14. `docs/modules/memory-knowledge/EXTERNAL_BRAIN_ARCHITECTURE_CONTRACT.md`
15. `docs/modules/memory-knowledge/OFFICE_RAG_REALITY_AND_GAP.md`
16. `docs/modules/memory-knowledge/EXTERNAL_BRAIN_REFACTOR_PLAN.md`
17. `docs/modules/orchestrator-kernel/AGENT_WORKING_RULES.md`

## Folder map

- `docs/modules/channel-gateway/`
  - channel-specific transport plans such as Zalo, and future Telegram docs
- `docs/modules/office-assistant/`
  - active product plan and office capability roadmap
- `docs/modules/orchestrator-kernel/`
  - runtime rules, kernel contracts, and operator runbook
- `docs/modules/memory-knowledge/`
  - external-brain, self-model, and retrieval contracts
- `docs/modules/observability-evals/`
  - telemetry standards, benchmark checklists, and reports
- `docs/modules/repo-map/`
  - repo reality, module map, and architecture audit
- `docs/deferred/lab-runtime/`
  - old LAB/runtime priority plans and demo deployment docs
- `docs/deferred/neural-computer/`
  - frozen experiment notes, protocols, templates, and evaluation logs

## Scope notes

- `docs/` is descriptive only; retrieval-critical truth belongs in `runtime/data/knowledge/` or `runtime/data/external_brain/`.
- Deferred folders remain useful as reference history, but they are not the source of current implementation priority.
- New docs should be written into the matching module folder instead of the root `docs/` folder.
