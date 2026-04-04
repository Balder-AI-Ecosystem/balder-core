# Core Component Coverage

## Muc tieu

Tai lieu nay la inventory de kiem tra cac thanh phan core cua he thong co bi bo sot trong audit hay khong.
Moi thanh phan quan trong phai co du 3 lop:

1. Source of truth trong code.
2. Reference retrievable trong `runtime/data/knowledge/`.
3. Quan he hoac topology retrievable trong `runtime/data/external_brain/graph_system/` neu thanh phan do nam tren runtime critical path.

## Coverage inventory

| Component | Source file | Runtime knowledge | Graph coverage | Status |
| --- | --- | --- | --- | --- |
| CLI entrypoint | `main.py`, `apps/cli.py` | `references/entrypoints_and_interfaces.md` | `architecture_graph/core_runtime_topology.md` | covered |
| API entrypoint | `apps/api.py` | `references/entrypoints_and_interfaces.md` | `architecture_graph/core_runtime_topology.md` | covered |
| Orchestrator core flow | `ecosystem/runtime/orchestrator.py` | `references/orchestrator_core_flow.md` | `architecture_graph/core_runtime_topology.md`, `dependency_graph/core_runtime_dependencies.md` | covered |
| Intent router | `ecosystem/cognition/intent.py` | `references/intent_router_and_model_roles.md` | `dependency_graph/core_runtime_dependencies.md` | covered |
| Knowledge merge layer | `ecosystem/memory/knowledge.py` | `references/knowledge_merge_layer.md` | `dependency_graph/core_runtime_dependencies.md`, `relationships/runtime_data_and_control_relationships.md` | covered |
| Search/scaffold layer | `ecosystem/memory/library.py` | `references/search_library_and_scaffold.md` | `dependency_graph/core_runtime_dependencies.md`, `relationships/runtime_data_and_control_relationships.md` | covered |
| LLM client | `ecosystem/llm/client.py` | `references/intent_router_and_model_roles.md`, `references/settings_runtime_state_and_model_policy.md` | `dependency_graph/core_runtime_dependencies.md` | covered |
| Model role mapping | `ecosystem/llm/models.py` | `references/intent_router_and_model_roles.md` | `entities/core_runtime_entities.md` | covered |
| Runtime settings | `ecosystem/config/settings.py` | `references/settings_runtime_state_and_model_policy.md` | `dependency_graph/core_runtime_dependencies.md` | covered |
| Execution runner | `ecosystem/execution/runner.py` | `references/execution_safety_and_runner.md` | `relationships/core_runtime_relationships.md` | covered |
| Execution safety gate | `ecosystem/execution/safety.py` | `references/execution_safety_and_runner.md` | `relationships/core_runtime_relationships.md` | covered |
| Observability events | `ecosystem/observability/events.py` | `references/observability_and_event_log.md` | `relationships/core_runtime_relationships.md` | covered |
| Cross-system locator map | multiple core files | `references/system_reality_map.md` | `architecture_graph/runtime_operational_flow.md`, `relationships/runtime_data_and_control_relationships.md` | covered |

## Audit rules

- Neu mot component nam tren runtime critical path ma khong co runtime knowledge reference, audit chua dat.
- Neu mot component giup agent hieu dependency hoac impact chain ma khong co graph coverage, audit chua dat.
- Tai lieu tong hop nhu `core_runtime_system.md` duoc phep ton tai, nhung khong duoc la noi duy nhat chua tri thuc cua component core.

## Current seed locations

- `runtime/data/knowledge/references/`
- `runtime/data/external_brain/graph_system/architecture_graph/`
- `runtime/data/external_brain/graph_system/dependency_graph/`
- `runtime/data/external_brain/graph_system/entities/`
- `runtime/data/external_brain/graph_system/relationships/`
