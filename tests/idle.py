"""Is someone using the PC? Desktop tests (keys, clipboard, windows) must only run when nobody is.

On 2026-10-01 desktop tests ran while the developer was typing and pasted test words into their work.
On 2026-11-09 a GPU model comparison ran while they worked: heavy runs go through heavy_run_gate() too.
On Linux the gate reads /dev/input (since 2026-12-11, when a GPU check started at once there and met a game).
"""
import ctypes
import os
import sys
import threading
import time


class _LII(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    if sys.platform.startswith("linux"):  # every keyboard, mouse and gamepad under /dev/input (dictado-dbae.7)
        from ecoscribe.platform.linux.sysutil import idle_seconds as linux_idle
        return linux_idle()
    li = _LII(8, 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000


def wait_idle(min_idle_s: float = 45, max_wait_s: float = 600) -> bool:
    """Wait until nobody has touched keyboard/mouse for min_idle_s. False if that never happens."""
    end = time.monotonic() + max_wait_s
    while idle_seconds() < min_idle_s:
        if time.monotonic() > end:
            return False
        time.sleep(2)
    return True


def _can_read_idle() -> bool:
    if sys.platform.startswith("linux"):
        import glob
        return any(os.access(p, os.R_OK) for p in glob.glob("/dev/input/event*"))
    return hasattr(ctypes, "windll")


def _stop_now(what: str) -> None:
    try:  # a child's parent may have stopped first: its stdout pipe is gone and print raises (Errno 22 on Windows)
        print(f"{what}: someone is using the PC again, stopping (rerun when it is idle)", flush=True)
    except (OSError, ValueError):
        pass
    finally:
        os._exit(4)  # always: a watcher that died on the print left the child running on the GPU


def heavy_run_gate(what: str, *, wait: bool = True, min_idle_s: float = 45, max_wait_s: float | None = None,
                   back_s: float = 5, poll_s: float = 2, stop=None):
    """Heavy runs (GPU benches, model comparisons, batches) only while nobody uses the PC.

    wait=True: block until min_idle_s of idle (up to ECOSCRIBE_IDLE_WAIT, default 1800 s), else exit without
    starting. Then a watcher calls stop() (default: exit at once) the moment keyboard or mouse input comes back.
    Child processes of a gated run pass wait=False: they only watch, so they stop together with the parent.
    ECOSCRIBE_FORCE_HEAVY=1 skips the gate (the user asked for the run while at the PC)."""
    if os.environ.get("ECOSCRIBE_FORCE_HEAVY"):
        return None
    if not _can_read_idle():
        print(f"{what}: no idle check on this OS, running", flush=True)
        return None
    if wait:
        if max_wait_s is None:
            max_wait_s = float(os.environ.get("ECOSCRIBE_IDLE_WAIT", "1800"))
        print(f"{what}: waiting for {min_idle_s:.0f} s of idle", flush=True)
        if not wait_idle(min_idle_s, max_wait_s):
            sys.exit(f"{what}: someone is using the PC, not started (heavy runs wait for {min_idle_s:.0f} s of idle)")
    stop = stop or (lambda: _stop_now(what))

    def watch():
        while idle_seconds() >= back_s:
            time.sleep(poll_s)
        stop()

    t = threading.Thread(target=watch, daemon=True, name="heavy-run-idle-watch")
    t.start()
    return t


class RealInputGuard:
    """Low-level hook that notices only REAL (non-injected) keyboard/mouse input.
    Our own SendInput events carry the injected flag and are ignored."""

    def __init__(self):
        import threading
        from ctypes import wintypes as w

        from ecoscribe.platform.windows.win32types import (HOOKPROC, KBDLLHOOKSTRUCT, LLKHF_INJECTED, LLMHF_INJECTED,
                                        MSLLHOOKSTRUCT, WH_KEYBOARD_LL, WH_MOUSE_LL, kernel32, user32)
        self.tripped = threading.Event()
        self.what = ""

        def on_kb(code, wp, lp):
            if code >= 0 and not (ctypes.cast(lp, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents.flags & LLKHF_INJECTED):
                self.what = "keyboard"
                self.tripped.set()
            return user32.CallNextHookEx(None, code, wp, lp)

        def on_ms(code, wp, lp):
            if code >= 0 and not (ctypes.cast(lp, ctypes.POINTER(MSLLHOOKSTRUCT)).contents.flags & LLMHF_INJECTED):
                self.what = "mouse"
                self.tripped.set()
            return user32.CallNextHookEx(None, code, wp, lp)

        self._procs = (HOOKPROC(on_kb), HOOKPROC(on_ms))

        def run():
            h = kernel32.GetModuleHandleW(None)
            self._hooks = [user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._procs[0], h, 0),
                           user32.SetWindowsHookExW(WH_MOUSE_LL, self._procs[1], h, 0)]
            msg = w.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass

        threading.Thread(target=run, daemon=True, name="real-input-guard").start()
        time.sleep(0.2)
