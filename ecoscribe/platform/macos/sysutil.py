"""winutil on macOS: single instance by file lock, no CUDA, no DPI call, a hard exit without teardown, who holds the GPU."""
from __future__ import annotations

import fcntl
import logging
import os
import re
import sys
from pathlib import Path

from ..browsers import is_browser, is_ecoscribe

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
    """True if we now hold the lock called `name`. A lock dies with its process, so a crash never
    leaves a stale one. Like the named mutex, a second try in the same process says False."""
    global _last
    fd = os.open(run_dir() / f"{safe(name)}.lock", os.O_RDWR | os.O_CREAT, 0o600)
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
    path = run_dir() / f"{safe(name)}.lock"
    if name in _locks:
        return True
    if not path.exists():
        return False
    fd = os.open(path, os.O_RDWR)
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
    return []


def full_speed() -> bool:
    """Windows' power-throttling opt-out (dictado-n2gd); macOS: nothing done here yet (FEATURES.md row)."""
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


def idle_seconds() -> float:
    """Seconds since the last key or mouse input: IOHIDSystem's HIDIdleTime, in nanoseconds (dictado-gzc3)."""
    import subprocess
    try:
        out = subprocess.run(["ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return 0.0
    m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
    return int(m.group(1)) / 1e9 if m else 0.0


HEAVY_GPU_PCT = 30.0  # same bar as Windows' HEAVY_3D_PCT: a heavy renderer runs at full rate, the desktop far under
COMPOSITOR = {"WindowServer"}  # draws every window (Windows' dwm.exe); it never counts
_GPU_ROW = re.compile(r'"IOUserClientCreator"\s*=\s*"pid (\d+), ([^"]*)"')
_GPU_TIME = re.compile(r'"accumulatedGPUTime"=(\d+)')


def gpu_times(ioreg_out: str) -> dict[int, tuple[str, int]]:
    """pid -> (process name, GPU time in ns so far), from `ioreg -r -c AGXDeviceUserClient -d 1`: one entry per
    Metal connection, the numbers behind Activity Monitor's GPU column. A process with several connections adds up."""
    out: dict[int, tuple[str, int]] = {}
    for block in ioreg_out.split("+-o ")[1:]:
        m = _GPU_ROW.search(block)
        if not m:
            continue
        pid, name = int(m.group(1)), m.group(2)
        ns = sum(int(t) for t in _GPU_TIME.findall(block))
        out[pid] = (name, out.get(pid, ("", 0))[1] + ns)
    return out


def busy_gpu(before: dict, after: dict, seconds: float, skip_pids=(), own_exe: str = "") -> str | None:
    """The first other process that used the GPU HEAVY_GPU_PCT % of the time between two gpu_times() samples, as a
    reason for the log and the window. Browsers (platform/browsers.py) and Ecoscribe's own processes (skip_pids, or the same name) never count."""
    if seconds <= 0:
        return None
    own, skip = own_exe.lower(), set(skip_pids)
    use = []
    for pid, (name, ns) in after.items():
        was = before.get(pid, (name, ns))[1]  # new since the first sample: no rate yet
        use.append((max(0, ns - was) / (seconds * 1e9) * 100, pid, name))
    for pct, pid, name in sorted(use, reverse=True):
        if pct < HEAVY_GPU_PCT:
            break
        if pid in skip or name in COMPOSITOR or (own and name.lower() == own) or is_ecoscribe(name) or is_browser(name):
            continue
        return f"{name or f'pid {pid}'} uses the graphics card"
    return None


def full_screen(windows, screens) -> bool:
    """windows: Quartz's on-screen window list, front to back; screens: (x, y, w, h) of each display. True when the
    front app's window covers a whole display: a program or video in full screen (Windows: QUNS_BUSY / D3D full
    screen). Menu bar, Dock and other overlay layers are skipped; a zoomed window leaves the menu bar, so it is not."""
    for w in windows:
        if w.get("kCGWindowLayer", 0) != 0 or not w.get("kCGWindowAlpha", 1):
            continue
        b = w.get("kCGWindowBounds") or {}
        box = (b.get("X"), b.get("Y"), b.get("Width"), b.get("Height"))
        return any(tuple(float(v) for v in s) == box for s in screens)
    return False


def _windows_and_screens():
    import Quartz
    opts = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
    windows = Quartz.CGWindowListCopyWindowInfo(opts, Quartz.kCGNullWindowID) or []
    err, ids, n = Quartz.CGGetActiveDisplayList(16, None, None)
    screens = []
    for d in (ids or [])[:n]:
        r = Quartz.CGDisplayBounds(d)
        screens.append((r.origin.x, r.origin.y, r.size.width, r.size.height))
    return windows, screens


def _ioreg_gpu() -> dict[int, tuple[str, int]]:
    import subprocess
    out = subprocess.run(["ioreg", "-r", "-c", "AGXDeviceUserClient", "-d", "1"],
                         capture_output=True, text=True, timeout=5).stdout
    return gpu_times(out)


def gpu_taken_by(skip_pids=(), screen=_windows_and_screens, sample=_ioreg_gpu, wait: float = 0.25) -> str | None:
    """Why another program holds the GPU now (a heavy program, a full-screen app), or None (dictado-qha4, the Mac half of
    dictado-e3mn). A failing check says None: the transcription runs as before."""
    import time
    try:
        windows, screens = screen()
        mine = set(skip_pids) | {os.getpid()}
        if full_screen([w for w in windows if w.get("kCGWindowOwnerPID") not in mine], screens):
            return "a full-screen app is in front"
    except Exception:
        pass
    try:
        before, t0 = sample(), time.monotonic()
        time.sleep(wait)  # a rate needs two samples
        after = sample()
        return busy_gpu(before, after, time.monotonic() - t0, skip_pids, os.path.basename(sys.executable))
    except Exception:
        return None
