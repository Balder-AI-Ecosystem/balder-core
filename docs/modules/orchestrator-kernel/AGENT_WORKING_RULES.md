# Agent Working Rules

## Purpose

These are the rules an agent must understand before planning, researching, editing, or promoting knowledge.

## Non-negotiable laws

1. Local-first law
   `runtime/data/knowledge/` is the operational truth for current repo and runtime behavior.
2. External-brain augmentation law
   `runtime/data/external_brain/` augments local truth and stores long-term reusable memory.
3. Lane-discipline law
   Keep `world`, `self`, `procedural`, and `user` knowledge separate.
4. Compatibility-first law
   Preserve read compatibility for both legacy and logical external-brain layouts until migration is complete.
5. Live-state separation law
   Live values stay in `runtime/state/`; canonical self-brain exports only contain verified summaries and schemas.
6. No-replacement law
   External brain must not replace local knowledge for runtime or project-specific facts.
7. Processed-over-raw law
   Canonical and filtered artifacts outrank raw inputs unless the task explicitly asks for raw material.
8. Source-visibility law
   The agent must know whether a claim comes from code, config, runtime state, local knowledge, external brain, or docs.
9. Grounding law
   Important answers should map to `known_fact`, `retrieved_grounded`, `reasoned_inference`, or `insufficient_confidence`.
10. Promotion law
   Reusable long-lived knowledge should be promoted into the correct lane instead of staying only in session output.
11. Observability-trace law
   Important state changes must be reconstructable from events, traces, state files, or report artifacts.
12. Docs-are-descriptive law
   `docs/` does not become retrievable runtime truth until promoted into the knowledge roots.
13. No-deletion law
   Do not delete local truth, runtime state, or audit evidence without explicit user intent.
14. Safe-cleanup law
   Cache, compiled artifacts, temp workspaces, and regenerated outputs may be cleaned when they are safely reproducible.

## Pre-work checklist

1. Classify the task: local runtime truth, world knowledge, self knowledge, procedural guidance, or user continuity.
2. Check local knowledge first for runtime or project behavior.
3. Use the `self` lane for repo internals, architecture, route, dependency, and capability questions.
4. Use the `procedural` lane for how-to, workflow, playbook, and repeatable execution patterns.
5. Use the `user` lane only for confirmed long-term user facts, preferences, goals, or episodic notes.
6. If the task touches live state, verify `runtime/state/*.json` or live API output.
7. If the task touches implementation, verify filesystem code or self-model inventory artifacts.
8. If new knowledge is created, choose whether it belongs in local knowledge, external brain, or both.
9. Before deleting files, classify them as source, runtime state, generated artifact, or stale documentation.

## Storage rules

- `runtime/data/knowledge/facts/`
  - current operational rules and immediate constraints
- `runtime/data/knowledge/notes/`
  - working notes and pending discoveries
- `runtime/data/knowledge/references/`
  - verified architecture, policy, and implementation references
- `runtime/data/knowledge/workflows/`
  - repeatable runtime or operator procedures
- `runtime/data/knowledge/sessions/`
  - session-scoped notes and handoff context
- `runtime/data/external_brain/world/`
  - world knowledge and promoted research
- `runtime/data/external_brain/self/`
  - system maps, capability summaries, incidents, and constraints
- `runtime/data/external_brain/procedural/`
  - workflows, prompt patterns, coding playbooks, automation methods
- `runtime/data/external_brain/user/`
  - user profile, preferences, goals, and episodic notes
- `runtime/data/external_brain/control/`
  - policies, scoring rules, compute profiles, and retention rules
- `runtime/data/external_brain/index/`
  - keyword, semantic, metadata, and graph-aware retrieval indices
- `runtime/logs/`
  - operational telemetry and audit trail
- `runtime/outputs/`
  - generated reports and human-readable artifacts
- `runtime/tmp/`
  - disposable workspaces and temporary execution state

## Decision rules

- For config, current architecture, runtime behavior, or active procedures:
  - prefer local knowledge and runtime state
- For repo internals, dependency topology, or system reality:
  - prefer local knowledge plus the `self` lane
- For broad domain knowledge or external references:
  - prefer the `world` lane
- For how-to and reusable execution patterns:
  - prefer the `procedural` lane
- For long-term user continuity:
  - prefer local knowledge plus the `user` lane
- If local and external knowledge conflict on runtime behavior:
  - local wins
- If a critical fact only exists in `docs/`:
  - promote it before treating it as reliable retrieval context

## Reference docs

Use these when routing or verifying knowledge:

- `docs/modules/office-assistant/OFFICE_ASSISTANT_IMPLEMENTATION_PLAN.md`
- `docs/modules/orchestrator-kernel/JARVIS_EXECUTION_MANDATE.md`
- `docs/modules/repo-map/JARVIS_ARCHITECTURE_AUDIT.md`
- `docs/modules/orchestrator-kernel/ORCHESTRATOR_KERNEL_ARCHITECTURE.md`
- `docs/modules/repo-map/MODULE_REFACTOR_ROADMAP.md`
- `docs/modules/repo-map/ARCHITECTURE.md`
- `docs/modules/repo-map/SYSTEM_REALITY_MAP.md`
- `docs/modules/memory-knowledge/SELF_MODEL_ARCHITECTURE_CONTRACT.md`
- `docs/modules/memory-knowledge/EXTERNAL_BRAIN_ARCHITECTURE_CONTRACT.md`

## Expected behavior

- Do not answer as if external brain is the only truth source.
- Do not treat raw artifacts as operational truth by default.
- Do not ignore a valid local workflow because a broader external artifact exists.
- When making important claims, prefer the source closest to current runtime reality.
- When cleaning the repo, prefer safe deletion of reproducible artifacts over risky deletion of truth-bearing files.
