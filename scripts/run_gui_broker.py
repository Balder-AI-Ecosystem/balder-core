from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ecosystem.config import get_settings
from ecosystem.execution.gui_broker import GuiBrokerService
from ecosystem.execution.software_tools import GuiToolAdapter, ToolActionRequest


def main() -> int:
    settings = get_settings()
    adapter = GuiToolAdapter(
        outputs_dir=settings.outputs_dir,
        state_dir=settings.state_dir,
        prefer_broker=False,
    )

    def process_request(payload: dict[str, object]) -> dict[str, object]:
        request = ToolActionRequest(
            adapter_name="gui",
            action=str(payload.get("action") or ""),
            target=payload.get("target"),
            parameters=dict(payload.get("parameters") or {}),
            timeout_seconds=int(payload.get("timeout_seconds") or 30),
        )
        return adapter.execute(request)

    service = GuiBrokerService(
        state_dir=settings.state_dir,
        process_request=process_request,
    )
    service.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
