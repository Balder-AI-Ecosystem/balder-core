from __future__ import annotations

import ctypes
import json
import os
import platform
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ecosystem.config import get_settings


@dataclass
class ComputeProfile:
    profile_id: str
    cpu: str
    ram_gb: float
    gpu: str
    vram_gb: float
    sandbox_mode: str
    server_available: bool


class HardwareProfiler:
    def __init__(self, *, state_dir: Path | None = None) -> None:
        settings = get_settings()
        self.state_dir = state_dir or settings.state_dir

    def assess(self, *, server_available: bool, sandbox_mode: str) -> tuple[ComputeProfile, str]:
        profile = ComputeProfile(
            profile_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            cpu=f"{platform.processor() or 'unknown-cpu'} | cores={os.cpu_count() or 0}",
            ram_gb=round(self._total_memory_gb(), 2),
            gpu=os.getenv("AUTOBOT_GPU_NAME", "unknown-gpu"),
            vram_gb=float(os.getenv("AUTOBOT_VRAM_GB", "0") or 0.0),
            sandbox_mode=sandbox_mode,
            server_available=server_available,
        )
        path = self.state_dir / "compute_profile.json"
        path.write_text(json.dumps(asdict(profile), ensure_ascii=False, indent=2), encoding="utf-8")
        return profile, str(path)

    def _total_memory_gb(self) -> float:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            state = MEMORYSTATUSEX()
            state.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)):
                return state.ullTotalPhys / (1024**3)
        if hasattr(os, "sysconf") and "SC_PAGE_SIZE" in os.sysconf_names and "SC_PHYS_PAGES" in os.sysconf_names:
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024**3)
        return 0.0
