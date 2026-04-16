# JARVIS Architecture Audit

## Purpose

This document audits the current repo so JARVIS can be refactored toward a module-first architecture without guessing.

It answers:

1. What is the live kernel today?
2. Which large runtime flows exist today?
3. Where is coupling still too high?
4. Which module boundaries are safe?
5. What should be extracted first?

## Audit scope

This audit is based on the live repo structure and execution paths in:

- `apps/`
- `ecosystem/`
- `lab/`
- `runtime/state/`
- `docs/modules/repo-map/ARCHITECTURE.md`
- `docs/modules/repo-map/SYSTEM_REALITY_MAP.md`

It is not a generic architecture proposal. It is a map of the repo as it exists now.

## Current root kernel

The practical root of the system is still:

- `apps/api.py`
- `apps/cli.py`
- `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/autonomy_control.py`
- `ecosystem/runtime/task_lifecycle.py`
- `ecosystem/runtime/workflow_engine.py`
- `ecosystem/runtime/guardian.py`

Today this root kernel is doing more than a clean kernel should.

It currently mixes:

- turn orchestration
- intent routing
- memory reads
- tool execution handoff
- autonomy control
- self-model routing
- policy and confirmation logic

That is the main architectural pressure point in the repo.

## Large runtime flows in the current repo

### 1. Chat and operator flow

Primary files:

- `apps/api.py`
- `apps/cli.py`
- `ecosystem/runtime/orchestrator.py`
- `ecosystem/cognition/intent.py`
- `ecosystem/llm/*`
- `ecosystem/memory/history.py`

Role:

- receive user turns
- interpret intent
- recover short context
- render final answer

### 2. Core orchestration and workflow flow

Primary files:

- `ecosystem/runtime/orchestrator.py`
- `ecosystem/runtime/autonomy_control.py`
- `ecosystem/runtime/task_lifecycle.py`
- `ecosystem/runtime/workflow_engine.py`
- `ecosystem/runtime/scheduler.py`
- `ecosystem/runtime/guardian.py`

Role:

- route work
- manage task and workflow lifecycle
- track state transitions
- coordinate retries, status, and health

### 3. Tool, LAB, and execution flow

Primary files:

- `ecosystem/execution/software_tools.py`
- `ecosystem/execution/sandbox.py`
- `ecosystem/execution/lab_runtime.py`
- `ecosystem/execution/desktop_actions.py`
- `lab/benchmarks/*`
- `ecosystem/evals/*`

Role:

- adapter-based tool execution
- LAB and sandbox control
- artifact verification
- benchmark and eval runs

### 4. Browser and desktop automation flow

Primary files:

- `ecosystem/execution/browser_extension.py`
- `ecosystem/execution/browser_debug.py`
- `ecosystem/execution/gui_broker.py`
- `ecosystem/execution/vision_inspector.py`

Role:

- browser extension bridge
- CDP bridge
- GUI fallback
- session continuity and reconnect recovery

### 5. Memory and retrieval flow

Primary files:

- `ecosystem/memory/knowledge.py`
- `ecosystem/memory/router.py`
- `ecosystem/memory/library.py`
- `ecosystem/memory/hybrid.py`
- `ecosystem/memory/grounding.py`
- `ecosystem/memory/navigation.py`
- `ecosystem/memory/strategy.py`

Role:

- local-first retrieval
- routing across memory lanes
- grounding and confidence labeling
- navigation and strategy persistence

### 6. Connectors and integration flow

Primary files:

- `ecosystem/connectors/*`
- `ecosystem/registry/tool_contract.py`
- connector-backed adapters in `ecosystem/execution/software_tools.py`

Role:

- connector state and auth
- capability contracts
- adapter availability and execution

### 7. Research and self-evolution flow

Primary files:

- `ecosystem/research/*`
- `ecosystem/self_upgrade/*`
- `ecosystem/seaf/*`

Role:

- research pulse
- method normalization
- self-audit
- safe self-upgrade
- specialist agent roles

### 8. Control-plane flow

Primary files:

- `ecosystem/governance/*`
- `ecosystem/self_model/*`
- `ecosystem/observability/*`
- `ecosystem/serving/*`
- `ecosystem/config/*`

Role:

- promotion and policy gates
- self-model inventory and export
- eventing and tracing
- serving policy and role registry
- global config

## Recommended module map

The current repo is best mapped into these top-level modules:

1. `orchestrator-kernel`
2. `chat-interface`
3. `execution-lab`
4. `browser-automation`
5. `memory-knowledge`
6. `connectors`
7. `research-self-evolution`
8. `control-plane`

This map matches the live code much better than the current package layout.

## Coupling audit

## High coupling

### `ecosystem/runtime/orchestrator.py`

This file is the highest-value extraction target because it currently touches:

- cognition
- memory
- LLM roles
- tool execution
- tracing
- autonomy control
- self-model routing

It should become a thin kernel entrypoint, not a broad integration hub.

### `ecosystem/execution/software_tools.py`

This is a second major integration hub.

It currently combines:

- contract-aware execution
- browser lanes
- GUI lanes
- LAB lanes
- connector-backed adapters
- confirmation and policy behavior

It should stay as an execution hub, but it should not also become the de facto integration framework for the entire repo.

## Medium coupling

### Runtime state files

Several flows share `runtime/state/*.json` as coordination state.

This is useful operationally but risky architecturally because:

- module ownership is not always explicit
- schema drift can break multiple lanes at once
- the kernel can become file-coupled instead of contract-coupled

### Observability and reporting paths

Many lanes write event and report artifacts.

That is good, but it means modularization must preserve:

- event schema
- report schema
- ownership of write paths

## Lower coupling

### Connectors

The connector lane is already moving in the right direction because:

- it has a manager layer
- it has a registry contract
- tool adapters can enable or disable by capability

This is one of the easiest future plugin lanes.

### Browser extension bridge

The browser lane now has:

- command queue lifecycle
- session handoff continuity
- reconnect recovery
- benchmark coverage

This makes it a good candidate for a clean dedicated module.

## Kernel boundary recommendation

The future kernel should own only:

- request intake from API or CLI
- normalized `TaskRequest`
- capability routing
- lifecycle and workflow state
- policy gates
- result aggregation
- event emission

The kernel should not own:

- chat rendering details
- retrieval implementation details
- connector auth implementation
- browser execution details
- benchmark implementation

## Shared contracts that must be standardized first

Before deep modularization, the repo needs stable shared contracts for:

- `TaskRequest`
- `TaskResult`
- `ModuleManifest`
- `CapabilityDescriptor`
- `ExecutionContext`
- `HealthSnapshot`
- `EventRecord`
- `FailureCategory`

Without these contracts, new modules will still require manual kernel edits.

## Safe first extraction order

1. Define kernel and module contracts.
2. Move chat-specific behavior behind a `chat-interface`.
3. Move execution and LAB behavior behind an `execution-lab` interface.
4. Make browser automation a dedicated module under execution.
5. Move connector registration to pure manifest-driven loading.
6. Extract memory and retrieval behind stable read and write interfaces.

## Unsafe extraction patterns

Do not modularize by:

- moving files without changing contracts
- keeping direct horizontal imports across modules
- letting new modules mutate shared runtime state without ownership rules
- adding special-case routing branches in the kernel for every module

## Decisions from this audit

1. The repo already has enough live structure to move toward a module architecture.
2. The kernel is not yet thin enough to support plug-in style expansion cleanly.
3. `orchestrator.py` is the highest-priority architectural extraction target.
4. `software_tools.py` should become a formal execution module boundary, not an ever-growing integration file.
5. Connectors and browser automation are the best early plugin-style lanes.

## Next documents

Use these after this audit:

- `docs/modules/orchestrator-kernel/ORCHESTRATOR_KERNEL_ARCHITECTURE.md`
- `docs/modules/repo-map/MODULE_REFACTOR_ROADMAP.md`
