# External Brain Refactor Plan

## Status

This document now acts as the implementation and status record for the external-brain refactor.

Dashboard work is intentionally out of scope because the dashboard was removed from the live repo.

## Scope delivered

The repo now has:

- a lane-based external-brain contract
- compatibility reads for legacy and logical layouts
- router-based lane selection with compute budgets
- world-brain promotion from `raw -> filtered -> canonical`
- isolated self-brain export rules
- procedural and user lane writers
- hybrid indexing and retrieval benchmarking
- answer grounding modes and contradiction handling
- migration manifests and archive manifests

## Workstream status

- `R0 - Operational gate`
  - code and runbook hooks exist; machine-specific prove-out remains an operator task whenever the runtime is deployed
- `R1 - Contract first`
  - done via `docs/modules/memory-knowledge/EXTERNAL_BRAIN_ARCHITECTURE_CONTRACT.md`, `config/external_brain_v2.json`, and `config/compute_profiles.json`
- `R2 - Compatibility layer`
  - done in `ecosystem/memory/library.py` and `ecosystem/memory/migration.py`
- `R3 - Retrieval router`
  - done in `ecosystem/memory/router.py` and `ecosystem/memory/knowledge.py`
- `R4 - World brain promotion pipeline`
  - done in `ecosystem/research/world_brain.py` and `ecosystem/research/pulse.py`
- `R5 - Self brain isolation`
  - done in `ecosystem/self_model/exporter.py` and `ecosystem/self_upgrade/self_audit.py`
- `R6 - Procedural brain and user brain`
  - done in `ecosystem/memory/lanes.py`
- `R7 - Hybrid retrieval infra`
  - done in `ecosystem/memory/hybrid.py`
- `R8 - Governance and answer contract`
  - done in `ecosystem/memory/grounding.py`, `ecosystem/memory/knowledge.py`, and `ecosystem/runtime/orchestrator.py`
- `R9 - Migration and cleanup`
  - done in `ecosystem/memory/migration.py` and `scripts/migrate_external_brain_v2.py`

## Validation coverage

The refactor is covered by focused regression tests, including:

- `tests/test_knowledge_router.py`
- `tests/test_world_brain_promotion.py`
- `tests/test_self_brain_and_lanes.py`
- `tests/test_hybrid_retrieval.py`
- `tests/test_answer_grounding.py`
- `tests/test_external_brain_migration.py`
- `tests/test_runtime_api.py`

## Architectural outcomes

The implemented design enforces these outcomes:

- runtime and repo questions bias toward `local + self`
- world questions bias toward `world`
- workflow questions bias toward `procedural`
- long-term continuity questions bias toward `local + user`
- answer confidence is explicit instead of implied
- compute ceilings change retrieval depth, not knowledge meaning
- migration is additive and manifest-driven instead of destructive

## Remaining operator responsibilities

The code work is complete for the non-dashboard scope, but these remain recurring operational tasks:

- run preflight, capability, soak, and prove-out on the target machine
- monitor canary and eval gates before promotion decisions
- decide when the legacy compatibility window can be closed

## Non-goals

This refactor does not attempt to:

- replace reasoning models with memory alone
- push all live state into external brain
- reintroduce a dashboard or web chat surface
- require a remote vector store before local benchmarks justify it
