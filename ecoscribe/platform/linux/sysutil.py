"""winutil on Linux: single instance by file lock (as on macOS), a hard exit without teardown, idle seconds from the
input devices. The CUDA preload lives in gpu_runtime.py (dictado-dbae.2); who holds the GPU: dictado-dbae.11."""
from __future__ import annotations

import fcntl
import glob
import logging
import os
import re
import select
import subprocess
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)
_locks: dict[str, int] = {}  # name -> fd holding the lock
_last: str | None = None


def run_dir() -> Path:
    from ... import paths
    d = paths.data_dir() / "run"
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe(name: str) -> str:
    """'Local\\EcoscribeSingleInstance' -> 'EcoscribeSingleInstance' (a file name)."""
    return re.sub(r"[^A-Za-z0-9._-]", "", name.split("\\")[-1]) or "ecoscribe"


def single_instance(name: str) -> bool:
    """True if we now hold the lock called `name`. A lock dies with its process, so a crash never leaves a stale one.
    Like the named mutex, a second try in the same process says False."""
    global _last
    fd = os.open(run_dir() / f"{safe(name)}.lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return False
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    _locks[name] = fd
    _last = name
    return True


def held(name: str) -> bool:
    """Does any process hold the lock called `name`? (named-mutex check, like OpenMutex)"""
    if name in _locks:
        return True
    path = run_dir() / f"{safe(name)}.lock"
    if not path.exists():
        return False
    fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def holds(name: str) -> bool:
    return name in _locks


def release_instance(name: str | None = None) -> None:
    """Let a freshly spawned copy take the lock (the last one taken, like winutil's one mutex)."""
    global _last
    name = name or _last
    fd = _locks.pop(name, None) if name else None
    if fd is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
    if name == _last:
        _last = None


def add_cuda_dll_dirs() -> list[str]:
    """Make cuBLAS findable before the engine loads (Windows adds its CUDA DLL folders here): open the GPU runtime
    pack's libraries, or a source run's pip copy, by full path (gpu_runtime.preload, dictado-dbae.2/.14). Called
    again once the runtime arrives; a library opened before isn't opened twice."""
    from ... import gpu_runtime
    return gpu_runtime.preload()


def full_speed() -> bool:
    """Windows' power-throttling opt-out (dictado-n2gd). Linux doesn't throttle a background process: nothing to do."""
    return False


def set_dpi_aware() -> None:
    pass


def hard_exit(code: int = 0) -> None:
    """Exit without interpreter teardown (models are never destroyed; same contract as Windows)."""
    try:
        sys.stdout and sys.stdout.flush()
        sys.stderr and sys.stderr.flush()
        logging.shutdown()
    finally:
        os._exit(code)


class InputActivity(threading.Thread):
    """When a key, the mouse or a pad was last used: one thread reads every input device it may open
    (/dev/input/event*, the `input` group the dictation key needs too) and only notes the time; nothing is kept.
    KDE on Wayland answers no idle-time call (GetSessionIdleTime: NotSupported), so this is the Linux idle clock.
    A device grabbed by the dictation key's hook sends nothing here, but the hook passes its keys on through
    Ecoscribe's own virtual keyboard, which is read like any other device. New devices are picked up every RESCAN_S."""

    RESCAN_S = 10.0

    def __init__(self, pattern: str = "/dev/input/event*", clock=time.monotonic):
        super().__init__(name="ecoscribe-input-activity", daemon=True)
        self.pattern, self.clock = pattern, clock
        self.last = clock()
        self.fds: dict[str, int] = {}
        self._stop = threading.Event()

    def readable(self) -> bool:
        return bool(self.fds)

    def rescan(self) -> None:
        paths = set(glob.glob(self.pattern))
        for gone in set(self.fds) - paths:
            self._close(gone)
        for p in sorted(paths - set(self.fds)):
            try:
                self.fds[p] = os.open(p, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                pass  # not in the input group (yet), or a device only root reads

    def _close(self, p: str) -> None:
        fd = self.fds.pop(p, None)
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass

    def step(self, timeout: float) -> None:
        """Wait up to `timeout` for input; any event on any device moves `last` to now."""
        if not self.fds:
            self._stop.wait(timeout)
            return
        ready, _, _ = select.select(list(self.fds.values()), [], [], timeout)
        for fd in ready:
            try:
                while os.read(fd, 4096):
                    pass
            except BlockingIOError:
                pass
            except OSError:  # unplugged
                for p, f in list(self.fds.items()):
                    if f == fd:
                        self._close(p)
        if ready:
            self.last = self.clock()

    def run(self) -> None:
        next_scan = 0.0
        while not self._stop.is_set():
            if self.clock() >= next_scan:
                self.rescan()
                next_scan = self.clock() + self.RESCAN_S
            try:
                self.step(1.0)
            except Exception:
                log.exception("input activity watcher")
                self._stop.wait(5.0)
        for p in list(self.fds):
            self._close(p)

    def stop(self) -> None:
        self._stop.set()

    def idle(self) -> float:
        return max(0.0, self.clock() - self.last)


_activity: InputActivity | None = None
_activity_lock = threading.Lock()


def idle_seconds() -> float:
    """Seconds since the last key or mouse input (dictado-gzc3). The first call starts the watcher and says 0 (no
    reading yet: a put-off save waits a little longer, never finishes under the user's hands). No readable device:
    systemd-logind's idle hint, else 0."""
    global _activity
    with _activity_lock:
        if _activity is None:
            _activity = InputActivity()
            _activity.rescan()
            _activity.start()
            return 0.0
    if _activity.readable():
        return _activity.idle()
    return _logind_idle()


def _logind_idle(run=None) -> float:
    import subprocess
    run = run or subprocess.run
    try:
        sid = os.environ.get("XDG_SESSION_ID") or "auto"
        out = run(["loginctl", "show-session", sid, "-p", "IdleHint", "-p", "IdleSinceHintMonotonic"],
                  capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return 0.0
    vals = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    if vals.get("IdleHint") != "yes":
        return 0.0
    try:
        since_us = int(vals.get("IdleSinceHintMonotonic", "0"))
    except ValueError:
        return 0.0
    return max(0.0, time.clock_gettime(time.CLOCK_MONOTONIC) - since_us / 1e6) if since_us else 0.0


HEAVY_GPU_PCT = 30.0  # as Windows and the Mac: a game or renderer runs far above it, the desktop and chat apps near 0
COMPOSITOR = {"kwin_wayland", "kwin_x11", "xwayland", "plasmashell", "gnome-shell", "mutter", "gamescope"}


def _pmon(run=subprocess.run) -> list[tuple[int, float]]:
    """(pid, % of the time the GPU's cores ran its work) per process, one nvidia-smi sample (dictado-dbae.11)."""
    r = run(["nvidia-smi", "pmon", "-c", "1", "-s", "u"], capture_output=True, text=True, timeout=5)
    rows = []
    for line in (r.stdout or "").splitlines():
        f = line.split()
        if len(f) < 4 or line.lstrip().startswith("#") or not f[1].isdigit():
            continue
        rows.append((int(f[1]), float(f[3]) if f[3].replace(".", "", 1).isdigit() else 0.0))
    return rows


def _comm(pid: int, proc: str = "/proc") -> str:
    try:
        return Path(proc, str(pid), "comm").read_text().strip()
    except OSError:
        return ""


def busy_gpu(rows, name, skip_pids=(), own: str = "") -> str | None:
    """The first other process at HEAVY_GPU_PCT % or more, as a reason for the log and the window. The compositor,
    browsers (platform/browsers.py) and Ecoscribe's own processes never count."""
    from ..browsers import is_browser, is_ecoscribe
    per_pid: dict[int, float] = {}
    for pid, pct in rows:
        per_pid[pid] = per_pid.get(pid, 0.0) + pct
    skip = set(skip_pids)
    for pid, pct in sorted(per_pid.items(), key=lambda kv: -kv[1]):
        if pct < HEAVY_GPU_PCT:
            break
        exe = name(pid)
        if pid in skip or exe.lower() in COMPOSITOR or (own and exe.lower() == own.lower()) or is_ecoscribe(exe) or is_browser(exe):
            continue
        return f"{exe or f'pid {pid}'} uses the graphics card"
    return None


def _full_screen() -> bool:
    from . import kwin
    w = kwin.active_window()
    return bool(w and w.get("full"))


def gpu_taken_by(skip_pids=(), full=_full_screen, rows=_pmon, name=_comm) -> str | None:
    """Why another program holds the graphics card now (a full-screen app in front, from KWin; a heavy program, from
    nvidia-smi), or None. A failing check says None: the transcription runs as before."""
    try:
        if full():
            return "a full-screen app is in front"
    except Exception:
        pass
    try:
        return busy_gpu(rows(), name, skip_pids, Path(sys.executable).name)
    except Exception:
        return None
