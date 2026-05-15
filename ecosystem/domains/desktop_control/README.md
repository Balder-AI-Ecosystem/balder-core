# Desktop Control Domain Boundary

Public import path:

```python
from ecosystem.domains.desktop_control import route_desktop_action, ToolActionManager
```

Responsibilities:

- Desktop action routing.
- Browser session observe/click/fill workflows.
- GUI broker actions.
- Screenshot/OCR/vision fallback.
- Desktop safety verification and confirmation gates.

Implementation package:

```text
ecosystem/domains/desktop_control/
```

Legacy imports via `ecosystem.execution` for the same modules remain as module aliases (see `ecosystem/execution/*.py` shims).

```text
browser_extension
```

New desktop-control code should import through this boundary where practical.
