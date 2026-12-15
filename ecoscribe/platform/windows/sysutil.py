"""winutil on Windows: single instance by named mutex, CUDA DLL dirs (the GPU runtime pack), DPI, a hard exit without DLL detach."""
from __future__ import annotations

import ctypes
import os
import re
import site
import sys
from pathlib import Path

from ..browsers import is_browser, is_ecoscribe


_mutex = None


def single_instance(name: str) -> bool:
    """True if we are the only holder of the named mutex."""
    global _mutex
    import win32api
    import win32event
    import winerror

    h = win32event.CreateMutex(None, False, name)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        win32api.CloseHandle(h)  # don't keep someone else's mutex alive (the restart wait loop polls this)
        return False
    _mutex = h
    return True


def held(name: str) -> bool:
    """Does any process hold the named mutex `name`? (the watchdog asks before starting another)"""
    try:
        import win32api
        import win32event
        h = win32event.OpenMutex(0x00100000, False, name)  # SYNCHRONIZE
        win32api.CloseHandle(h)
        return True
    except Exception:
        return False


def release_instance() -> None:
    """Let a freshly spawned copy take the single-instance mutex."""
    global _mutex
    if _mutex is not None:
        import win32api
        win32api.CloseHandle(_mutex)
        _mutex = None


def cuda_roots() -> list[str]:
    """Folders with nvidia/<lib>/bin under them, in search order: the GPU runtime pack (dictado-7e1),
    the app's own folder (installers <= 1.17 bundled the DLLs there), then site-packages (a source run)."""
    roots = []
    try:
        from ...gpu_runtime import dll_root
        rt = dll_root()
        if rt is not None:
            roots.append(str(rt))
    except Exception:  # never stop the app over it: CUDA then fails and the engine runs on the CPU
        pass
    if getattr(sys, "frozen", False):
        roots.append(getattr(sys, "_MEIPASS", str(Path(sys.executable).parent)))
    roots += list(site.getsitepackages())
    try:
        roots.append(site.getusersitepackages())
    except Exception:
        pass
    return roots


_added: set[str] = set()


def add_cuda_dll_dirs() -> list[str]:
    """Make the CUDA 12 DLLs (nvidia/*/bin) loadable by ctranslate2: os.add_dll_directory for Python's
    loader, PATH for ctranslate2's own LoadLibrary of cublas. Called again once the runtime arrives."""
    added = []
    for root in cuda_roots():
        nv = Path(root) / "nvidia"
        if not nv.is_dir():
            continue
        for bin_dir in nv.glob("*/bin"):
            if str(bin_dir) in _added:
                continue
            try:
                os.add_dll_directory(str(bin_dir))
            except (OSError, AttributeError):
                continue
            _added.add(str(bin_dir))
            added.append(str(bin_dir))
    if added:  # in root order, ahead of what was there: the runtime pack wins over any other copy
        os.environ["PATH"] = os.pathsep.join(added + [os.environ.get("PATH", "")])
    return added


class _Throttle(ctypes.Structure):  # PROCESS_POWER_THROTTLING_STATE
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]


def full_speed() -> bool:
    """Opt this process out of Windows' power throttling (EcoQoS): True when Windows took it.

    Windows runs a windowless process such as the engine worker as background work on a hybrid CPU's
    efficiency cores. The speech model's decode loop is CPU-bound, so large-v3 took ~1.1 s per 9 s clip
    there and ~0.73 s on the performance cores (i5-14400F, 2026-12-03, dictado-n2gd)."""
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        state = _Throttle(1, 1, 0)  # version 1; EXECUTION_SPEED is ours to set, and off
        return bool(k32.SetProcessInformation(k32.GetCurrentProcess(), 4, ctypes.byref(state),  # ProcessPowerThrottling
                                              ctypes.sizeof(state)))
    except (OSError, AttributeError):  # Windows older than 10 1709: no power throttling to turn off
        return False


def set_dpi_aware() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def hard_exit(code: int = 0) -> None:
    """Exit without interpreter teardown.

    CTranslate2/CUDA crash with 0xC0000409 in their DLL detach code after a long
    (>30 s) transcription, measured 2026-10-02 in frozen and plain Python, even
    with os._exit. TerminateProcess skips DLL detach. Callers clean up first (mic,
    mute, tray); this flushes logs and ends the process.
    """
    import logging
    try:
        sys.stdout and sys.stdout.flush()
        sys.stderr and sys.stderr.flush()
        logging.shutdown()
    finally:
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint)
        k32.TerminateProcess(k32.GetCurrentProcess(), code)
        os._exit(code)  # not reached


class _LastInput(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    """Seconds since the last key or mouse input (a meeting saved later waits for an idle PC, dictado-gzc3)."""
    li = _LastInput(ctypes.sizeof(_LastInput), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000


# -- who holds the graphics card (dictado-e3mn) --------------------------------------------------------------
# A heavy program and a meeting's transcription fought over the GPU (both slow). Two signals, both cheap: a
# full-screen app in front, or another process, not a browser (platform/browsers.py), drawing hard on the 3D engine (averaged
# since the last ask). Per-process video memory is not used: its counter read 36 GB for dwm.exe on an 8 GB card.
HEAVY_3D_PCT = 30.0  # a heavy renderer runs at full rate; the desktop and chat apps stay under 1 % (2026-12-08)
FULL_SCREEN = {2, 3}  # QUNS_BUSY (a full-screen app), QUNS_RUNNING_D3D_FULL_SCREEN
_PID = re.compile(r"^pid_(\d+)_.*engtype_3D", re.IGNORECASE)


def busy_3d(rows, name, skip_pids=(), own_exe: str = "") -> str | None:
    """rows: (PDH instance name, 3D use %) per engine. The first other process at HEAVY_3D_PCT or more, as a
    reason for the log and the window; Ecoscribe's own processes (skip_pids, or the same exe name) never count."""
    per_pid: dict[int, float] = {}
    for inst, pct in rows:
        m = _PID.match(str(inst))
        if m:
            per_pid[int(m.group(1))] = per_pid.get(int(m.group(1)), 0.0) + float(pct or 0)
    own = own_exe.lower()
    for pid, pct in sorted(per_pid.items(), key=lambda kv: -kv[1]):
        if pct < HEAVY_3D_PCT:
            break
        exe = name(pid)
        if pid in set(skip_pids) or (own and exe and exe.lower() == own) or is_ecoscribe(exe) or is_browser(exe):
            continue
        return f"{exe or f'pid {pid}'} uses the graphics card"
    return None


def _quns() -> int | None:
    state = ctypes.c_int(0)
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return None
    return state.value


class _PdhValue(ctypes.Structure):
    _fields_ = [("CStatus", ctypes.c_ulong), ("doubleValue", ctypes.c_double)]


class _PdhItem(ctypes.Structure):
    _fields_ = [("szName", ctypes.c_wchar_p), ("FmtValue", _PdhValue)]


_pdh: list = []  # [query, counter]: kept open, so each ask reads the average since the last one


def _engines() -> list[tuple[str, float]]:
    """(instance, 3D use %) of every GPU engine of type 3D, from the Windows performance counters (PDH)."""
    import time
    pdh = ctypes.windll.pdh
    if not _pdh:
        q, c = ctypes.c_void_p(), ctypes.c_void_p()
        if pdh.PdhOpenQueryW(None, None, ctypes.byref(q)) != 0:
            raise OSError("PdhOpenQueryW failed")
        if pdh.PdhAddEnglishCounterW(q, "\\GPU Engine(*engtype_3D)\\Utilization Percentage", None, ctypes.byref(c)) != 0:
            pdh.PdhCloseQuery(q)
            raise OSError("no GPU Engine counter")
        pdh.PdhCollectQueryData(q)
        time.sleep(0.25)  # a rate needs two samples: the first ask measures a quarter second
        _pdh.extend([q, c])
    q, c = _pdh
    if pdh.PdhCollectQueryData(q) != 0:
        raise OSError("PdhCollectQueryData failed")
    size, n = ctypes.c_ulong(0), ctypes.c_ulong(0)
    pdh.PdhGetFormattedCounterArrayW(c, 0x200, ctypes.byref(size), ctypes.byref(n), None)  # PDH_FMT_DOUBLE
    if not size.value:
        return []
    buf = (ctypes.c_byte * size.value)()
    if pdh.PdhGetFormattedCounterArrayW(c, 0x200, ctypes.byref(size), ctypes.byref(n), buf) != 0:
        raise OSError("PdhGetFormattedCounterArrayW failed")
    items = ctypes.cast(buf, ctypes.POINTER(_PdhItem))
    return [(items[i].szName, items[i].FmtValue.doubleValue) for i in range(n.value) if items[i].FmtValue.CStatus in (0, 1)]


def _exe_name(pid: int) -> str | None:
    k32 = ctypes.windll.kernel32
    k32.OpenProcess.restype = ctypes.c_void_p
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        buf, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
        if not k32.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, buf, ctypes.byref(size)):
            return None
        return os.path.basename(buf.value)
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def gpu_taken_by(skip_pids=(), quns=_quns, engines=_engines, name=_exe_name) -> str | None:
    """Why another program holds the graphics card now (a heavy program, a full-screen app), or None. A failing check
    says None: the transcription runs as before."""
    try:
        if quns() in FULL_SCREEN:
            return "a full-screen app is in front"
    except Exception:
        pass
    try:
        return busy_3d(engines(), name, skip_pids, os.path.basename(sys.executable))
    except Exception:
        return None
