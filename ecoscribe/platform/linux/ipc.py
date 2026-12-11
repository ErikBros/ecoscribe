"""ipc on Linux: reload signal, window focus, launching another copy, ending a window process left without its window
(see ecoscribe/ipc.py). Unix datagram sockets as on macOS; /proc for the stale window process."""
from __future__ import annotations

import logging
import os
import signal as _sig
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import signals

log = logging.getLogger(__name__)
RELOAD_EVENT = "Local\\EcoscribeReload"
UI_MUTEX = "Local\\EcoscribeUI"
UI_TITLE = "Ecoscribe"
UI_FOCUS = "Local\\EcoscribeUIFocus"  # the window process listens here (no FindWindow on Wayland)


def signal_reload(name: str = RELOAD_EVENT) -> bool:
    """Ask the running background app to restart with the saved config."""
    return signals.signal(name)


class ReloadWatcher(threading.Thread):
    def __init__(self, on_reload, name: str = RELOAD_EVENT):
        super().__init__(name="ecoscribe-reload", daemon=True)
        self.on_reload = on_reload
        self._l = signals.Listener(name)

    def run(self) -> None:
        while True:
            data = self._l.wait(None)
            if data is None:
                return
            try:
                self.on_reload()
            except Exception:
                log.exception("reload handler failed")

    def stop(self) -> None:
        self._l.close()


def self_command(args: list[str]) -> list[str]:
    """How to start another copy of this program (the installed binary or dev Python)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, *args]
    return [sys.executable, "-m", "ecoscribe", *args]


def _package_parent() -> str:
    return str(Path(__file__).resolve().parents[3])  # ecoscribe/platform/linux/ipc.py -> the folder holding ecoscribe/


def spawn(args: list[str]) -> subprocess.Popen:
    """A detached copy: own session, so it outlives us (a restart) and never shares our terminal."""
    devnull = subprocess.DEVNULL
    return subprocess.Popen(self_command(args), cwd=_package_parent(), start_new_session=True, close_fds=True,
                            stdin=devnull, stdout=devnull, stderr=devnull, env={**os.environ, "PYTHONUNBUFFERED": "1"})


def focus_ui() -> bool:
    """Bring an already open Ecoscribe window to the front. True if there was one."""
    return signals.signal(UI_FOCUS, b"focus")


def focus_listener() -> signals.Listener:
    """The window process's end of UI_FOCUS: wait() gives b"focus" or b"page:<name>" from a second launch."""
    return signals.Listener(UI_FOCUS)


def open_ui(page: str | None = None) -> None:
    """Open the window, or focus it if it's already open."""
    if page and signals.signal(UI_FOCUS, b"page:" + page.encode()):
        return
    if not page and focus_ui():
        return
    spawn(["--ui"] + (["--page", page] if page else []))


def _exe(pid: int, proc: Path) -> str | None:
    try:
        return os.readlink(proc / str(int(pid)) / "exe")
    except OSError:
        return None


def _same_program(a: str, b: str) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)


def end_stale_ui(pid: int | None, exe: str | None = None, proc: Path = Path("/proc"), kill=os.kill,
                 wait_s: float = 3.0) -> bool:
    """dictado-jaty: end the process that holds the one-window lock with no window, only when it is a copy of this
    same program, and wait for it to go. True when it went. Called only after focus_ui() found no window."""
    from .procs import alive
    if not pid or int(pid) == os.getpid():
        return False
    found = _exe(pid, proc)
    if not found:
        return False
    if not _same_program(found, exe or sys.executable):
        log.warning("window lock: pid %s is %s, not ours: left alone", pid, found)
        return False
    try:
        kill(int(pid), _sig.SIGKILL)
    except ProcessLookupError:
        return False
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        if not alive(pid, proc):
            return True
        time.sleep(0.05)
    return False
