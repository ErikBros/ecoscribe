"""ipc on Windows: named events and FindWindow (macOS: ecoscribe/platform/macos/ipc.py)."""
from __future__ import annotations

import logging
import subprocess
import sys
import threading

import win32con
import win32event

from ...ipc import RELOAD_EVENT, UI_TITLE, _package_parent, self_command

log = logging.getLogger(__name__)


def signal_reload(name: str = RELOAD_EVENT) -> bool:
    """Ask the running background app to restart with the saved config."""
    try:
        h = win32event.OpenEvent(win32con.EVENT_MODIFY_STATE, False, name)
    except Exception:
        return False
    win32event.SetEvent(h)
    return True


class ReloadWatcher(threading.Thread):
    def __init__(self, on_reload, name: str = RELOAD_EVENT):
        super().__init__(name="ecoscribe-reload", daemon=True)
        self.on_reload = on_reload
        self._event = win32event.CreateEvent(None, False, False, name)  # auto-reset
        self._stop = win32event.CreateEvent(None, True, False, None)

    def run(self) -> None:
        while True:
            r = win32event.WaitForMultipleObjects([self._event, self._stop], False, win32event.INFINITE)
            if r == win32event.WAIT_OBJECT_0 + 1:
                return
            try:
                self.on_reload()
            except Exception:
                log.exception("reload handler failed")

    def stop(self) -> None:
        win32event.SetEvent(self._stop)


def spawn(args: list[str]) -> subprocess.Popen:
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    exe = self_command(args)
    if not getattr(sys, "frozen", False) and exe[0].lower().endswith("python.exe"):
        exe[0] = exe[0][:-len("python.exe")] + "pythonw.exe"  # no console window in dev
    return subprocess.Popen(exe, cwd=_package_parent(), creationflags=flags, close_fds=True)


UI_CLASS = "WindowsForms10."  # pywebview's window on Windows


def find_ui() -> int:
    """The user's open Ecoscribe window, or 0 (dictado-le7). Only a visible pywebview window counts: Windows 11
    gives a browser tab titled "Ecoscribe" an Explorer stand-in window with that title, and the tests' quiet
    copies are hidden windows with it too; taking either for the app's window meant Open showed nothing."""
    import win32gui
    found: list[int] = []

    def match(hwnd, _):
        if (win32gui.GetWindowText(hwnd) == UI_TITLE and win32gui.IsWindowVisible(hwnd)
                and win32gui.GetClassName(hwnd).startswith(UI_CLASS)):
            found.append(hwnd)
        return not found

    try:
        win32gui.EnumWindows(match, None)
    except Exception:  # EnumWindows raises when the callback stops it early
        pass
    return found[0] if found else 0


def focus_ui() -> bool:
    """Bring an already open Ecoscribe window to the front. True if there was one."""
    import win32gui
    hwnd = find_ui()
    if not hwnd:
        return False
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    return True


def _same_program(a: str, b: str) -> bool:
    """Same executable; pythonw.exe counts as python.exe (the window runs under pythonw in dev)."""
    import os

    def norm(p):
        p = os.path.normcase(os.path.abspath(p))
        return p[:-len("w.exe")] + ".exe" if p.endswith("pythonw.exe") else p
    return norm(a) == norm(b)


def end_stale_ui(pid: int | None, exe: str | None = None) -> bool:
    """dictado-jaty: end the process that holds the one-window lock with no window, only when it is a copy of
    this same program, and wait for it to go. True when it went. Called only after focus_ui() found no window."""
    import ctypes
    import os
    from ctypes import wintypes
    if not pid or int(pid) == os.getpid():
        return False
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
    k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    h = k32.OpenProcess(0x1000 | 0x0001 | 0x00100000, False, int(pid))  # query limited | terminate | synchronize
    if not h:
        return False
    try:
        if k32.WaitForSingleObject(h, 0) == 0:  # already gone
            return False
        buf, size = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
        if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return False
        if not _same_program(buf.value, exe or sys.executable):
            log.warning("window lock: pid %s is %s, not ours: left alone", pid, buf.value)
            return False
        if not k32.TerminateProcess(h, 1):
            return False
        return k32.WaitForSingleObject(h, 3000) == 0
    finally:
        k32.CloseHandle(h)
