# Tool Governance Boundary

Public import path:

```python
from ecosystem.governance_layer.tool_registry import ToolAdapterRegistry
```

Responsibilities:

- Tool adapter contracts.
- Risk classes and confirmation policy support.
- Module manifest registry.
- Control-plane integration.
- Future capability permission matrix.

Current implementation spans:

```text
ecosystem/registry
ecosystem/control_plane
ecosystem/governance
```

Governance code should avoid importing domain implementations directly unless it is defining explicit policy over them.

