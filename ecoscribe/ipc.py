"""Tiny IPC between the background app and the window: one named event + process launch
(per platform: ecoscribe/platform/windows/ipc.py, ecoscribe/platform/macos/ipc.py), and the meeting worker's
handles: adopt it by pid after a restart, its stop event (ecoscribe/platform/*/procs.py)."""
from __future__ import annotations

import sys
from pathlib import Path

RELOAD_EVENT = "Local\\EcoscribeReload"
UI_MUTEX = "Local\\EcoscribeUI"
UI_TITLE = "Ecoscribe"
PAGE_FILE = "ui_page.txt"  # Windows: the page an open window should show next (Api.take_page reads it once)


def self_command(args: list[str]) -> list[str]:
    """How to start another copy of this program (installed exe or dev Python)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "ecoscribe", *args]


def _package_parent() -> str:
    return str(Path(__file__).resolve().parent.parent)


def open_ui(page: str | None = None) -> None:
    """Open the window, or focus it if it's already open and turn it to `page`."""
    if focus_ui():
        if page:
            ask_page(page)
        return
    spawn(["--ui"] + (["--page", page] if page else []))


def show_ui(page: str) -> None:
    """Open the window on `page`, or only bring it to the front when it's already open: its page stays as it is
    (the update pop-up shows over whatever the user has open, unsaved Settings included; dictado-9zeo.1)."""
    if focus_ui():
        return
    spawn(["--ui", "--page", page])


def ask_page(page: str) -> None:
    """Tell the open window to show `page` (it checks every second): a notice's button, a box's Open."""
    from . import paths
    try:
        (paths.data_dir() / PAGE_FILE).write_text(page, encoding="utf-8")
    except OSError:
        pass


if sys.platform == "darwin":  # macOS: same names over Unix sockets (ecoscribe/platform/macos/ipc.py)
    from .platform.macos.ipc import (RELOAD_EVENT, UI_FOCUS, UI_MUTEX, UI_TITLE, ReloadWatcher, _package_parent,  # noqa: F811,F401
                          focus_listener, focus_ui, open_ui, self_command, signal_reload, spawn)
elif sys.platform.startswith("linux"):  # Unix sockets as on macOS, /proc (ecoscribe/platform/linux/ipc.py)
    from .platform.linux.ipc import (RELOAD_EVENT, UI_FOCUS, UI_MUTEX, UI_TITLE, ReloadWatcher, _package_parent,  # noqa: F811,F401
                          end_stale_ui, focus_listener, focus_ui, open_ui, self_command, signal_reload, spawn)
else:  # named events, FindWindow (ecoscribe/platform/windows/ipc.py)
    from .platform.windows.ipc import ReloadWatcher, end_stale_ui, focus_ui, signal_reload, spawn  # noqa: F401

if sys.platform == "darwin":  # pids and signals; the stop event is a no-op (the worker stops on DIR/stop)
    from .platform.macos.procs import PidProc, StopEvent, attach_pid  # noqa: F401
elif sys.platform.startswith("linux"):  # /proc; the stop event is a no-op as on macOS
    from .platform.linux.procs import PidProc, StopEvent, attach_pid  # noqa: F401
else:  # kernel32 handles, the named stop event
    from .platform.windows.procs import PidProc, StopEvent, attach_pid  # noqa: F401
