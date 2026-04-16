# Self Model Architecture Contract

## Purpose

This contract defines how the system is allowed to "know itself". It exists to stop three failure modes:

1. confusing docs or graphs with live code
2. confusing runtime state with summaries
3. confusing inference with verified fact

## Definition

The self model is the set of verified artifacts and routing rules that let the system answer questions about its own implementation, runtime state, topology, evidence, and constraints.

It is not only a graph, and it is not only a doc set.

## Truth hierarchy

1. Filesystem source code
2. `runtime/state/*.json` and live API responses
3. `config/*.json`
4. tests and eval outputs
5. self-model inventory, route-index, and state-schema artifacts in `runtime/state/`
6. events and traces
7. self-brain exports under `runtime/data/external_brain/self/`
8. `docs/*`
9. generic external summaries

## Allowed claim types

Every self claim must be labeled as one of:

- `verified_from_code`
- `verified_from_runtime_state`
- `verified_from_config`
- `verified_from_tests_or_evals`
- `inferred_from_graph_or_trace`
- `unknown_needs_inspection`

If a claim cannot be labeled, it is not a valid self-model claim.

## Query routing rules

### 1. Implementation queries

Examples:

- `endpoint /runtime/preflight o file nao`
- `module nao import knowledge.py`
- `self_brain export manifest o dau`

Required sources:

- filesystem code
- self-model inventory artifacts
- route index artifacts

Docs and graph summaries are not enough on their own.

### 2. Runtime state queries

Examples:

- `watchdog dang healthy khong`
- `runtime reports co overdue khong`
- `scheduler co dang chay khong`

Required sources:

- `runtime/state/*.json`
- live API output when available

Docs and graphs are not runtime-state truth.

### 3. Topology queries

Examples:

- `knowledge lane noi voi self lane nhu the nao`
- `module nao thuoc autonomy lane`
- `route nao cham den knowledge search`

Preferred sources:

- self-model inventory and route index
- self-brain exports
- system reality map
- traces when the question is about live flow behavior

### 4. Incident queries

Examples:

- `error moi nhat nam o lane nao`
- `trace fail vi dependency nao`

Required sources:

- events
- traces
- watchdog, recovery, and eval state

## Artifact taxonomy

The self model must maintain five artifact classes:

1. `inventory artifacts`
   - files, modules, symbols, routes, scripts, static assets
2. `state artifacts`
   - runtime, policy, service, and eval state schemas or manifests
3. `topology artifacts`
   - system maps, route graphs, dependency summaries
4. `evidence artifacts`
   - traces, incidents, drift, failure registry, eval reports
5. `contract artifacts`
   - truth hierarchy, routing rules, and claim policy

## Inventory contract

Minimum inventory fields:

- `path`
- `module_id`
- `artifact_type`
- `live_lane`
- `verified_from`
- `imports`
- `symbols`
- `routes` when present

Inventory is `filesystem-verified`.

If a file cannot be parsed, inventory must record a `parse_error` instead of silently skipping it.

## Self-brain export contract

The export layer may write verified summaries into the self lane, including:

- `self/system_map/architecture/self_model_inventory.json`
- `self/system_map/dependencies/self_model_routes.json`
- `self/capability/runtime_capability.json`
- `self/constraints/runtime_state_schema.json`

The export layer must not copy live runtime values into canonical self-brain artifacts. Live values stay in `runtime/state/`.

## Drift contract

Drift reporting must catch at least:

- code that exists but is missing from self-model topology
- topology or docs that claim modules no longer present in code
- route changes that are not reflected in self-model artifacts
- runtime state files used by code but missing from manifests or contracts
- docs claiming capabilities that inventory or eval evidence cannot support

## Epistemic discipline

The system must not:

- say `module does not exist` before checking the filesystem
- say `it is running` before checking runtime state or live API output
- say `the system can do X` without test or eval support when capability evidence is required
- say `graph shows Y` as if that proved implementation already exists

The system may say:

- `inventory confirms`
- `runtime state confirms`
- `trace shows`
- `graph suggests`

## Self-model gate

`self_model_ok = true` only when:

- self-model inventory artifacts exist
- inventory freshness is within acceptable bounds
- drift findings do not hide core system reality
- basic self-model queries can be answered from verified sources

If `self_model_ok = false`:

- research may continue
- strong claims about internals should be softened
- invasive self-upgrade proposals should not rely on stale docs or graph assumptions

## Non-goals

This contract does not require keeping the whole repo in prompt context.

It only requires asking the right source, respecting truth hierarchy, and labeling what is verified versus inferred.
