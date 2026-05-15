# Knowledge Graph Boundary

Public import path:

```python
from ecosystem.intelligence.graph import RepoGraphView, ScopeResolver
```

Responsibilities:

- Repo topology and ecosystem taxonomy projection.
- Flow/module/capability graph payload.
- Scope resolution for code and agent work.
- Runtime graph monitor.

Implementation package:

```text
ecosystem/intelligence/graph
```

Legacy imports via `ecosystem.graph.*` remain as thin re-exports for compatibility.

The graph boundary is part of the intelligence layer, even though it also supports docs, UI, and runtime observability.

