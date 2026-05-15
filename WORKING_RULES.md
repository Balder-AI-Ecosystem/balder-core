# Repository Working Rules (Graph Priority)
 
This repository utilizes a graph-based module map and a kernel-module architecture. Use the graph as the primary navigation layer before reading or editing code.
 
During the refactoring process, not all markdown files in `docs/` are equally up-to-date. Prioritize reading the living documentation in `docs/architecture/` before following historical notes in `docs/update/` or `docs/deferred/`.
 
## Mandatory Workflow
 
For every non-trivial code task:
 
1. Define the scope first.
2. Identify the target kernel module.
3. Read the scope-specific context pack.
4. Only read files verified by the scope pack.
5. Expand the scope only when there is a specific reason.
6. Report the files read and files intentionally ignored during review or audit.
 
## Scope Resolver
 
Use the repo graph scope resolver before performing broad file exploration:
 
```http
POST /repo-graph/resolve-scope
```
 
Example request:
 
```json
{
  "task_text": "fix browser registration submit gate",
  "current_file": "ecosystem/domains/desktop_control/software_tools.py",
  "mode": "fix",
  "max_initial_files": 6,
  "max_scope_expansion": 3
}
```
 
Response returns:
 
- `target_module`
- `related_modules`
- `allowed_paths`
- `read_order`
- `tests`
- `avoid_paths`
- `confidence`
 
## Repo Graph Sources
 
- `GET /repo-graph/data` returns the module/flow/capability graph.
- `POST /repo-graph/resolve-scope` returns the file-level scope pack.
- `GET /traces/live` returns the live runtime trace state for debugging active issues.
 
## Ecosystem Classification
 
The graph payload displays architectural classifications used in ecosystem refactoring:
 
- `ecosystem_layer`
- `domain_module`
- `components`
- `architecture_path`
 
Use these fields to reason at the correct level:
 
- `kernel`: coordination, intent, control gate, execution handoff.
- `domain`: memory, AI Lab, office, desktop control, connectors, channels, voice, hardware.
- `intelligence`: model runtime, graph, self-model, agent roles.
- `governance`: tool registry, contracts, policy, privacy, audit.
- `evaluation`: regression, readiness, benchmarks.
- `runtime_surface`: API, chat UI, repo-graph, and configuration surfaces.
 
Machine-readable classifications are located at:
 
```text
ecosystem/intelligence/graph/ecosystem_taxonomy.py
```
 
Human-facing classifications are currently found in the living architecture documentation:
 
```text
docs/architecture/ARCHITECTURE.md
docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md
```
 
Phase 6 refactoring is **completed**. Legacy root packages in `ecosystem/` have been removed; imports must cross architectural boundaries. Recommended replacement documentation:
 
```text
docs/architecture/ARCHITECTURE.md
docs/architecture/JAVIS_ROUTING_ARCHITECTURE.md
docs/modules/orchestrator-kernel/ORCHESTRATOR_KERNEL_ARCHITECTURE.md
```
 
## Architectural Boundary Imports
 
New code should only use boundary imports:
 
```python
from ecosystem.kernel.orchestrator import run_turn
from ecosystem.domains.memory import MemoryKnowledgeModule
from ecosystem.domains.desktop_control import route_desktop_action
from ecosystem.domains.ai_lab import ExecutionLabModule
from ecosystem.intelligence.graph import RepoGraphView
from ecosystem.evaluation_layer.regression import EvalRunner
from ecosystem.governance_layer.tool_registry import ToolAdapterRegistry
from ecosystem.governance_layer.policies import PromotionGate
```
 
Do not add business logic to shim modules; they only exist for import compatibility.
 
## Mode-Specific Rules
 
To fix/review a module:
 
- Use `resolve-scope`.
- Read the `read_order` first.
- Prioritize tests linked from `tests`.
- Stay within `allowed_paths` unless there is evidence needing expansion.
 
## Test Discipline
 
Tests are grouped by boundary/module in `tests/`. Do not create new `test_*.py` files at the root `tests/` without a very clear reason.
 
Current mapping:
 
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
 
Only the following are allowed at the root `tests/`:
 
- `conftest.py`
- `README.md`
 
When modifying code, run tests by gate instead of habitually running the full suite:
 
- route: `tests/routing/`
- runtime: `tests/runtime/`
- browser + desktop: `tests/browser_agent/`, `tests/desktop_control/`
- office + connectors: `tests/office/`, `tests/connectors/`
- memory + kernel: `tests/memory/`, `tests/kernel/`
- heavy: `tests/benchmarks/`, `tests/system/`
 
To survey/audit the repo:
 
- Read `/repo-graph/data` first.
- Summarize flows and modules before opening code.
- Only read representative files.
- Use graph relationships to identify hubs, coupling, missing tests, and risk boundaries.
 
To debug runtime:
 
- Read `/traces/live` first.
- Map error trace nodes to modules in the repo.
- Then call `resolve-scope` for the suspected module.
 
## Key Modules
 
- `orchestrator_kernel`: runtime turn routing, confirmation gate, workflow state. Boundary: `ecosystem.kernel.orchestrator`.
- `cognition_router`: intent analysis and routing. Boundary: `ecosystem.kernel.intent`.
- `action_router`: source of truth for surface routing. Current routing authority is `ecosystem.domains.action_router.reducer.reduce_route`; `surfaces.py` is just a shim for signal collection and `TurnSurfaceDecision` creation.
- `memory_knowledge`: history, RAG, grounding, navigation memory. Boundary: `ecosystem.domains.memory`.
- `llm_serving`: model client, roles, serving policies. Boundary: `ecosystem.intelligence.llm_serving`.
- `browser_automation`: browser extension, CDP, GUI broker, desktop automation. Boundary: `ecosystem.domains.desktop_control`.
- `execution_lab`: core-side compatibility boundary with the `skill-lab` service. Core boundary: `ecosystem.domains.ai_lab`; direct `skill-lab` contracts now only include runtime snapshot, health snapshot, runtime probe, and delegated tool action. In the target architecture, these capabilities are treated as a tool catalog routed by the core via manifest + protocol adapter.
- `graph_runtime`: repo graph, scope resolver, live trace graph. Boundary: `ecosystem.intelligence.graph`.
- `observability_evals`: legacy compatibility code in core; do not add new benchmark/eval/dashboard coupling to `skill-lab` or the core dashboard.
- `control_plane`: registry, governance, policy gate. Boundary: `ecosystem.governance_layer.tool_registry`.
- `seaf_agents`: roles like scientist/coder/critic/judge/reviewer. Boundary: `ecosystem.intelligence.agents`.
- `self_model`: system inventory and self-profile. Boundary: `ecosystem.intelligence.self_model`.
- `apps_surface`: FastAPI, chat surface, and repo graph UI. Boundary: `ecosystem.runtime_surface.api`.
 
## Core-Skill Contract Notes
 
When reading or modifying boundaries related to the skill repo, apply the following rules:
 
- The target standard is `MCP/tool protocol`.
- Registry + `skill.yaml` remains the source of truth for discovery and routing metadata.
- `capability` is currently understood as `tool id` during the transition phase.
- Local imports and custom HTTP execute envelopes are only compatibility transports, not long-term architectural standards.
 
## File Reading Discipline
 
Do not start with broad recursive searches unless the scope resolver is unavailable or returns low confidence. If broad search is necessary, state the reason and keep the query narrow.
 
## Routing Notes
 
If the task is related to the router:
 
- The sole routing authority is `ecosystem.domains.action_router.reducer.reduce_route`.
- `surfaces.py` is only a shim.
- `orchestrator.py` must not return to being a source of routing truth.
- Office/web handlers must not re-plan the lane if a valid `route_envelope` already exists.
