from .cdp_adapter import CdpExecutionAdapter
from .download_manager import DownloadIntent, remember_download_intent
from .extension_sensor_bridge import extension_sensor_merge
from .playwright_adapter import PlaywrightExecutionAdapter, playwright_available
from .selection_policy import choose_execution_lane

__all__ = [
    "CdpExecutionAdapter",
    "DownloadIntent",
    "PlaywrightExecutionAdapter",
    "choose_execution_lane",
    "extension_sensor_merge",
    "playwright_available",
    "remember_download_intent",
]
