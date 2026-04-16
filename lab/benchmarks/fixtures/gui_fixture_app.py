from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_state(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Controlled GUI fixture for software interaction benchmark.")
    parser.add_argument("--state-path", required=True)
    parser.add_argument("--window-title", required=True)
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    state_path = Path(args.state_path).resolve()
    base_state = {
        "pid": os.getpid(),
        "window_title": args.window_title,
        "state_path": str(state_path),
        "updated_at": _now(),
    }

    try:
        import tkinter as tk
    except Exception as exc:
        _write_state(
            state_path,
            {
                **base_state,
                "status": "error",
                "error": f"tkinter unavailable: {exc}",
            },
        )
        return 1

    try:
        root = tk.Tk()
        root.title(args.window_title)
        root.geometry("720x240+96+96")
        root.minsize(520, 220)
        root.configure(bg="#f3f6fb")
        try:
            root.attributes("-topmost", True)
        except tk.TclError:
            pass

        header = tk.Label(
            root,
            text="JARVIS GUI benchmark fixture",
            font=("Segoe UI", 14, "bold"),
            bg="#f3f6fb",
            fg="#162033",
        )
        header.pack(anchor="w", padx=24, pady=(20, 10))

        helper = tk.Label(
            root,
            text="Type into the field below. The benchmark reads the state file to verify delivery.",
            font=("Segoe UI", 10),
            bg="#f3f6fb",
            fg="#45556f",
        )
        helper.pack(anchor="w", padx=24)

        value = tk.StringVar(value="")
        status_label = tk.Label(
            root,
            text="Waiting for input",
            font=("Segoe UI", 11),
            bg="#f3f6fb",
            fg="#204d8a",
        )
        status_label.pack(anchor="w", padx=24, pady=(18, 8))

        entry = tk.Entry(
            root,
            textvariable=value,
            font=("Consolas", 14),
            width=42,
            relief="solid",
            bd=1,
        )
        entry.pack(anchor="w", padx=24)

        mirror = tk.Label(
            root,
            text="",
            font=("Consolas", 12),
            bg="#f3f6fb",
            fg="#10263f",
        )
        mirror.pack(anchor="w", padx=24, pady=(16, 0))

        def persist(status: str, *, note: str | None = None, error: str | None = None) -> None:
            payload: dict[str, object] = {
                **base_state,
                "status": status,
                "text": value.get(),
                "text_length": len(value.get()),
                "updated_at": _now(),
            }
            if note:
                payload["note"] = note
            if error:
                payload["error"] = error
            _write_state(state_path, payload)

        def sync_view(*_args: object) -> None:
            current = value.get()
            status_label.configure(text="Input received" if current else "Waiting for input")
            mirror.configure(text=current)
            persist("ready", note="text_changed")

        def keep_focus() -> None:
            try:
                root.deiconify()
                root.lift()
                root.focus_force()
                entry.focus_force()
            except tk.TclError:
                return
            if not value.get():
                root.after(400, keep_focus)

        def on_close() -> None:
            persist("closed", note="window_closed")
            root.destroy()

        def release_topmost() -> None:
            try:
                if str(root.attributes("-topmost")) == "1":
                    root.attributes("-topmost", False)
            except tk.TclError:
                return

        value.trace_add("write", sync_view)
        root.protocol("WM_DELETE_WINDOW", on_close)
        root.bind("<Escape>", lambda _event: on_close())
        root.after(150, keep_focus)
        root.after(1500, release_topmost)

        persist("ready", note="window_initialized")
        root.mainloop()
        return 0
    except Exception as exc:
        _write_state(
            state_path,
            {
                **base_state,
                "status": "error",
                "error": str(exc),
                "updated_at": _now(),
            },
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
