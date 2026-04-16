from __future__ import annotations

import os
import time
from pathlib import Path, PurePosixPath


def _replace_path_with_windows_retry(
    source: Path,
    target: Path,
    *,
    attempts: int = 6,
    delay_seconds: float = 0.25,
) -> None:
    for attempt in range(max(1, attempts)):
        try:
            source.replace(target)
            return
        except PermissionError:
            if os.name != "nt":
                raise
            try:
                if target.exists():
                    target.unlink()
            except PermissionError:
                pass
            if attempt == attempts - 1:
                return
            time.sleep(delay_seconds * (attempt + 1))


def _patch_terminal_bench_container_paths() -> None:
    if os.name != "nt":
        return
    try:
        from terminal_bench.terminal import docker_compose_manager
        from terminal_bench.terminal import tmux_session
    except Exception:
        return

    docker_compose_manager.DockerComposeManager.CONTAINER_TEST_DIR = PurePosixPath("/tests")
    tmux_session.TmuxSession._GET_ASCIINEMA_TIMESTAMP_SCRIPT_CONTAINER_PATH = PurePosixPath(
        "/tmp/get-asciinema-timestamp.sh"
    )

    def logging_path(self):
        return PurePosixPath(
            docker_compose_manager.DockerComposeManager.CONTAINER_SESSION_LOGS_PATH
        ) / f"{self._session_name}.log"

    def recording_path(self):
        if self._disable_recording:
            return None
        return PurePosixPath(
            docker_compose_manager.DockerComposeManager.CONTAINER_SESSION_LOGS_PATH
        ) / f"{self._session_name}.cast"

    tmux_session.TmuxSession.logging_path = property(logging_path)
    tmux_session.TmuxSession._recording_path = property(recording_path)

    try:
        from terminal_bench.handlers.asciinema_handler import AsciinemaHandler
    except Exception:
        return

    def merge_markers_with_windows_retry(self):
        if not self._markers or not self._recording_path.exists():
            return None

        temp_path = self._recording_path.with_suffix(".tmp")
        self._write_merged_recording(temp_path)
        _replace_path_with_windows_retry(temp_path, self._recording_path)
        return None

    AsciinemaHandler.merge_markers = merge_markers_with_windows_retry

    try:
        from terminal_bench.registry.client import RegistryClient
    except Exception:
        return

    original_download_dataset = RegistryClient.download_dataset

    def normalize_shell_scripts(dataset_path):
        cache_root = Path.home() / ".cache" / "terminal-bench"
        try:
            dataset_path = Path(dataset_path)
            dataset_path.resolve().relative_to(cache_root.resolve())
        except Exception:
            return
        for script_path in dataset_path.rglob("*.sh"):
            try:
                data = script_path.read_bytes()
                normalized = data.replace(b"\r\n", b"\n")
                if normalized != data:
                    script_path.write_bytes(normalized)
            except OSError:
                continue

    def download_dataset_with_lf_scripts(self, *args, **kwargs):
        dataset_path = original_download_dataset(self, *args, **kwargs)
        normalize_shell_scripts(dataset_path)
        return dataset_path

    RegistryClient.download_dataset = download_dataset_with_lf_scripts


_patch_terminal_bench_container_paths()
