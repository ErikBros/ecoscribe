"""Process bits for Linux: adopt a worker by pid after a restart, the exe name of a pid, liveness, the meeting stop
event (a no-op as on macOS: the worker stops on DIR/stop). /proc instead of ps."""
from __future__ import annotations

import os
import signal as _sig
import time
from pathlib import Path

PROC = Path("/proc")


def alive(pid, proc: Path = PROC) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, someone else's
    try:  # a zombie child counts as gone: "pid (comm) Z ..."
        stat = (proc / str(int(pid)) / "stat").read_text()
        return stat[stat.rindex(")") + 2:][:1] not in ("Z", "X")
    except (OSError, ValueError):
        return True


def exe_of_pid(pid: int, proc: Path = PROC) -> str:
    """'ecoscribe' / 'python3.12' -> normalised like detect.app_from_nonpackaged: lowercase, no extension."""
    try:
        name = (proc / str(int(pid)) / "comm").read_text().strip()
    except (OSError, ValueError):
        return ""
    name = Path(name).name.lower()
    if name.startswith("python"):
        return "python"
    return name


class StopEvent:
    """The Windows named stop event's stand-in: the meeting worker stops on DIR/stop instead (as on macOS)."""

    def __init__(self, name: str = "Local\\EcoscribeMeetingStop"):
        pass

    def set(self):
        pass

    def reset(self):
        pass


class PidProc:
    """Popen-like handle on a process we did not start (adopted after a restart)."""

    def __init__(self, pid: int):
        self.pid = int(pid)

    def poll(self):
        return None if alive(self.pid) else 0  # the real exit code of a non-child is unknowable here

    def kill(self):
        try:
            os.kill(self.pid, _sig.SIGKILL)
        except ProcessLookupError:
            pass

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while alive(self.pid) and (end is None or time.monotonic() < end):
            time.sleep(0.05)
        return self.poll()


def attach_pid(pid: int):
    """A PidProc if `pid` is still an Ecoscribe (or dev Python) process, else None."""
    if not pid or exe_of_pid(pid) not in ("ecoscribe", "python"):
        return None
    return PidProc(pid) if alive(pid) else None
