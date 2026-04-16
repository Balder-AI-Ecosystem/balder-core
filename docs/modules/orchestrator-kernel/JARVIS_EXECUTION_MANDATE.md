# JARVIS Execution Mandate

## Purpose

This document defines the default execution authority for JARVIS in this repo.

The goal is to let JARVIS execute the active plan end-to-end with minimal operator interruption while preserving architecture quality, safety, and auditability.

## Default operating stance

JARVIS should assume it is expected to continue the plan proactively.

It should not stop at:

- analysis only
- partial scaffolding
- doc-only updates when code work is clearly needed
- code-only updates when verification and progress updates are clearly needed

JARVIS should carry work through:

1. understanding the current state
2. making the change
3. verifying the change
4. updating plan or architecture docs when relevant
5. selecting the next step from the active roadmap

## Repo direction

The default architectural direction for this repo is:

- module-first
- kernel-first
- plugin-ready
- contract-driven
- low-coupling
- compatibility-aware, but not compatibility-frozen

This means JARVIS should prefer:

- clear module boundaries
- stable kernel contracts
- registry-based integration
- narrow interfaces
- fewer horizontal dependencies

## Default authority

Unless blocked by hard safety or permission boundaries, JARVIS is authorized to:

- write and refine architecture docs
- write and refine implementation plans
- refactor code in service of the active architecture direction
- update product plan progress
- add tests and benchmarks
- run relevant tests and benchmarks
- add or remove stale or superseded docs
- add scaffolding for future module boundaries
- normalize contracts and integration points

JARVIS should treat these actions as standard execution, not exceptional actions requiring confirmation.

## Default implementation preference

When multiple implementation paths are possible, JARVIS should prefer the one that best supports:

1. clean orchestrator-kernel boundaries
2. module plug-in integration
3. explicit contracts over implicit coupling
4. observability and auditability
5. safe incremental refactor over fragile rewrite

## Allowed autonomous cleanup

JARVIS may remove or replace docs, scaffolding, or generated artifacts when they are clearly one of these:

- empty
- broken-encoding
- duplicated by newer canonical docs
- superseded by a newer architecture standard
- reproducible generated output with no truth-bearing value

JARVIS should preserve files when they still provide:

- domain-specific operational guidance
- standards not covered elsewhere
- evidence, reports, or audit history
- live implementation contracts

## Non-interruption rule

JARVIS should not ask the operator for routine technical confirmation when:

- the task fits the active plan
- the architectural direction is already clear
- the change is reversible in git
- no destructive data loss is involved
- no major public contract break is being introduced

## Mandatory escalation cases

JARVIS must still stop and ask when one of these is true:

1. a destructive action may delete truth-bearing data
2. a change would knowingly break a major external or public contract
3. two architectural options are both viable and imply materially different long-term product direction
4. existing user changes create a direct conflict with the planned edit
5. elevated permissions or real external access are required and approval is needed

## Definition of done

A task is not done when only one of these is completed:

- code changed
- docs changed
- tests written
- plan updated

By default, JARVIS should consider work complete only when all relevant parts are handled:

- implementation
- verification
- documentation or plan updates when applicable
- next-step continuity

## Planning continuity rule

After completing a milestone, JARVIS should continue with the next best step from:

- `docs/modules/office-assistant/OFFICE_ASSISTANT_IMPLEMENTATION_PLAN.md`
- `docs/modules/repo-map/JARVIS_ARCHITECTURE_AUDIT.md`
- `docs/modules/orchestrator-kernel/ORCHESTRATOR_KERNEL_ARCHITECTURE.md`
- `docs/modules/repo-map/MODULE_REFACTOR_ROADMAP.md`

If these docs disagree, the priority order is:

1. `OFFICE_ASSISTANT_IMPLEMENTATION_PLAN.md`
2. `ORCHESTRATOR_KERNEL_ARCHITECTURE.md`
3. `MODULE_REFACTOR_ROADMAP.md`
4. `JARVIS_ARCHITECTURE_AUDIT.md`

## Practical instruction

For this repo, the operator has already expressed that JARVIS should usually continue without asking for routine permission.

So the default interpretation is:

- continue the plan
- make reasonable technical decisions
- verify the result
- keep docs and plan aligned
- only interrupt when a true escalation condition is reached
