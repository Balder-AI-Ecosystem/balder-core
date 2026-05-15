# External Brain Architecture Contract

## Scope

This contract defines the retrieval-facing and write-facing architecture for `runtime/data/external_brain/`.

It must stay valid across local, degraded, and hybrid serving modes.

## Live implementation

The contract is implemented by these live modules:

- `ecosystem/domains/memory/router.py`
- `ecosystem/domains/memory/library.py`
- `ecosystem/domains/memory/knowledge.py`
- `ecosystem/domains/memory/hybrid.py`
- `ecosystem/domains/memory/grounding.py`
- `ecosystem/research/world_brain.py`
- `ecosystem/research/pulse.py`
- `ecosystem/intelligence/self_model/exporter.py`
- `ecosystem/self_upgrade/self_audit.py`
- `ecosystem/domains/memory/lanes.py`
- `ecosystem/domains/memory/migration.py`
- `scripts/migrate_external_brain_v2.py`

## Lane taxonomy

Primary retrieval lanes:

- `world`
  - general knowledge, references, filtered research, and canonical world artifacts
- `self`
  - system map, capabilities, constraints, incidents, and verified repo/runtime summaries
- `procedural`
  - workflows, prompt patterns, coding playbooks, and automation methods
- `user`
  - confirmed user profile, preferences, goals, and episodic notes

Support lanes:

- `control`
  - ingestion, retrieval, retention, trust, and compute policy
- `index`
  - keyword, semantic, metadata, and graph-aware retrieval data

## Source rules

- `runtime/data/knowledge/` remains the local-first operational truth.
- `runtime/data/external_brain/` augments local truth and stores long-term reusable memory.
- If local and external brain conflict on runtime behavior, local wins.
- Raw world inputs must not outrank canonical or verified artifacts without an explicit reason.

## Compatibility contract

Runtime must read both the legacy layout and the logical lane-based layout.

Legacy-to-logical compatibility includes:

- `knowledge_base/*` -> `world.canonical.*`
- `raw_data/*` -> `world.raw.*`
- `core_knowledge/*` -> `world.domain.*`
- `engineering/*` -> `world.domain.engineering.*`
- `graph_system/*` -> `self.system_map.*`
- `skills_library/*` -> `procedural.*`
- `memory.episodic_memory/*` -> `user.episodic_notes.*`
- `memory.failures_lessons/*` -> `self.incidents.lessons.*`
- `configs/*` -> `control.*`
- `indexing/*` -> `index.*`

Mass rename is not required for read compatibility.

## Retrieval contract

- World questions prioritize `world`.
- Repo, JARVIS, runtime, and architecture questions prioritize `local + self`.
- How-to and workflow questions prioritize `procedural`.
- Long-term user continuity questions prioritize `local + user`.

`KnowledgeRouter` must select:

- `primary_lane`
- `lane_order`
- compute budget from `config/compute_profiles.json`
- local-priority behavior when the question is about repo/runtime truth

`ExternalBrainLibrary` must expose:

- `lane`
- `zone`
- `canonical_zone`
- metadata used for trust and freshness rerank

`HybridIndexManager` may add keyword, semantic, metadata, and graph-aware ranking when the active profile allows it.

## Write-side contract

### World lane

`ecosystem/research/world_brain.py` is responsible for:

- `raw -> filtered -> canonical` promotion
- claim extraction
- freshness and trust tracking
- knowledge-gap backlog artifacts

### Self lane

`ecosystem/intelligence/self_model/exporter.py` and `ecosystem/self_upgrade/self_audit.py` are responsible for:

- exporting verified self-model summaries
- keeping live runtime values out of canonical self artifacts
- writing export and manifest evidence into `runtime/state/`

### Procedural lane

`ProceduralBrainManager` is responsible for:

- procedural schema creation
- workflow, prompt-pattern, coding-playbook, and automation artifacts
- legacy `skills_library` promotion

### User lane

`UserBrainManager` is responsible for:

- user policy and retention rules
- profile and preference artifacts
- goal and episodic-note writes with confirmation-aware retention

## Metadata minimum

Canonical artifacts should expose these fields when available:

- `title`
- `source`
- `source_type`
- `captured_at`
- `fresh_until`
- `trust_score`
- `verification_status`
- `tags`
- `summary`
- `related_entities`

## Grounding contract

Answers built from external-brain retrieval should map to one of:

- `known_fact`
- `retrieved_grounded`
- `reasoned_inference`
- `insufficient_confidence`

Contradictions between local and external evidence must degrade confidence instead of being hidden.

## Compute profile contract

The active profile must define at least:

- `profile_id`
- `serving_mode`
- `reasoning_tier`
- `max_context_budget`
- `rerank_budget`
- `retrieval_depth_budget`
- `allowed_operations`
- `fallback_order`

Current canonical profiles are:

- `degraded_local`
- `balanced_local`
- `hybrid_deep`

Changing hardware or serving topology may change the active profile, but it must not change the meaning of stored knowledge.

## Migration contract

Migration is additive.

## Cap nhat ownership 2026-05-03

Refactor hien tai da chuyen self-model va memory ownership sang namespace moi:

- self-model nam duoi `ecosystem/intelligence/self_model/`
- memory runtime/domain nam duoi `ecosystem/domains/memory/`

Lane semantics va retrieval/write contract khong doi, nhung moi tai lieu va tooling moi phai tham chieu namespace hien tai thay vi duong dan legacy.

`ExternalBrainMigrationManager` must:

- copy legacy artifacts into logical lanes when needed
- leave compatibility reads intact during the transition window
- write `runtime/state/external_brain_migration_manifest.json`
- write `runtime/state/external_brain_archive_manifest.json`

## Non-goals

This contract does not require a vector database, a dashboard, or provider-specific storage.

It only requires lane-correct storage, budget-aware retrieval, grounded answers, and safe migration.
