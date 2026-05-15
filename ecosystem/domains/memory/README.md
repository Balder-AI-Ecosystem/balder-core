# Memory Domain Boundary

Public import path:

```python
from ecosystem.domains.memory import MemoryKnowledgeModule, NavigationMemory
```

Responsibilities:

- Chat history and session memory.
- Local knowledge retrieval context.
- Navigation memory for named destinations.
- Future cognitive memory: episodic, semantic, procedural, failure, preference, and recall.

Implementation package:

```text
ecosystem/domains/memory/
```

Legacy imports via `ecosystem.memory` remain as module aliases (see `ecosystem/memory/*.py`).
