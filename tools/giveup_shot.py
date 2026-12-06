"""A picture of the real give-up message (dictado-4w7f.8), drawn from the app's own code. Windows only.

    wpy "$APP_W\\tools\\giveup_shot.py" "C:\\Users\\<you>\\AppData\\Local\\Temp\\<task>\\giveup.png" [--hidden-desktop]

--hidden-desktop: the same box on a second, invisible Windows desktop of this session (CreateDesktop), so
nothing shows on the user's screen and no idle wait is needed; the picture is that real box, drawn by Windows.

Waits for 45 s of idle (the box is real and topmost, so it shows on the desktop for about a second) and stops
when someone touches the keyboard or mouse. Shows Windows' own MessageBoxW with the watchdog's text, title and
flags (supervise.gave_up_text, GAVE_UP_TITLE, desktop.GAVE_UP_FLAGS) from this process, without opening
Explorer, captures that one window with PrintWindow and closes it again on every way out. An invented report
for Claude is made next to the picture and removed afterwards. Writes only next to the picture: give it a
temp folder, never Downloads. Not part of the test suite. Exit 0: picture written; 3: someone was using the PC.
"""
from __future__ import annotations

import ctypes
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PW_RENDERFULLCONTENT = 2
WM_CLOSE = 0x0010


def find_box(title: str, timeout_s: float = 5.0) -> int | None:
    """This process's message box called `title` (dialog class #32770)."""
    import win32gui
    import win32process
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        found = []

        def mine(hwnd, _):
            if (win32gui.GetClassName(hwnd) == "#32770" and win32gui.GetWindowText(hwnd) == title
                    and win32process.GetWindowThreadProcessId(hwnd)[1] == os.getpid()):
                found.append(hwnd)
            return True
        win32gui.EnumWindows(mine, None)
        if found:
            return found[0]
        time.sleep(0.05)
    return None


def _visible_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """The window as it shows on screen (DWMWA_EXTENDED_FRAME_BOUNDS), or None."""
    import ctypes.wintypes as wt
    r = wt.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wt.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        return None
    return r.left, r.top, r.right, r.bottom


def capture(hwnd: int, out: Path) -> tuple[int, int]:
    """The whole window, frame and title bar included, as PNG."""
    import win32gui
    import win32ui
    from PIL import Image
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    w, h = right - left, bottom - top
    wdc = win32gui.GetWindowDC(hwnd)
    src = win32ui.CreateDCFromHandle(wdc)
    mem = src.CreateCompatibleDC()
    bmp = win32ui.CreateBitmap()
    bmp.CreateCompatibleBitmap(src, w, h)
    mem.SelectObject(bmp)
    try:
        if not ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), PW_RENDERFULLCONTENT):
            raise OSError("PrintWindow failed")
        info = bmp.GetInfo()
        img = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bmp.GetBitmapBits(True), "raw", "BGRX", 0, 1)
        vis = _visible_rect(hwnd)  # without Windows 10/11's invisible resize border (drawn black here)
        if vis:
            img = img.crop((vis[0] - left, vis[1] - top, vis[2] - left, vis[3] - top))
        img.save(out)
    finally:
        win32gui.DeleteObject(bmp.GetHandle())
        mem.DeleteDC()
        src.DeleteDC()
        win32gui.ReleaseDC(hwnd, wdc)
    return img.size


def _hidden_desktop():
    """A desktop of its own in this session: windows on it are real but never on the user's screen."""
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    u.CreateDesktopW.restype = wt.HANDLE
    h = u.CreateDesktopW("EcoscribeGiveupShot", None, None, 0, 0x10000000, None)  # GENERIC_ALL
    if not h:
        raise OSError("CreateDesktop failed")
    return h


def _on(desk) -> None:
    """This thread's windows go to `desk` (before it makes any)."""
    import ctypes.wintypes as wt
    if desk is not None and not ctypes.windll.user32.SetThreadDesktop(wt.HANDLE(desk)):
        raise OSError("SetThreadDesktop failed")


def main(argv: list[str]) -> int:
    hidden = "--hidden-desktop" in argv
    argv = [a for a in argv if a != "--hidden-desktop"]
    if sys.platform != "win32" or len(argv) != 2:
        print("usage (Windows): giveup_shot.py <out.png> [--hidden-desktop]")
        return 2
    from ecoscribe import crash, winutil
    from ecoscribe.platform.windows import desktop
    from ecoscribe.supervise import GAVE_UP_TITLE, gave_up_text
    from tests.idle import idle_seconds, wait_idle
    out = Path(argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    desk = _hidden_desktop() if hidden else None
    if not hidden:
        print("waiting for 45 s of idle", flush=True)
        if not wait_idle(45, max_wait_s=float(os.environ.get("ECOSCRIBE_IDLE_WAIT", "600"))):
            print("someone is using the PC: no picture (rerun when it is idle)")
            return 3
    winutil.set_dpi_aware()
    rep = out.parent / "invented-crash-report"
    rep.mkdir(exist_ok=True)
    (rep / "fault.log").write_text('Current thread 0x1 (most recent call first):\n'
                                   '  File "ecoscribe\\engine.py", line 42 in run\n', encoding="utf-8")
    events = [{"t": time.time() - 60 * i, "code": 0xC0000005, "frozen": False, "report": rep} for i in (2, 1, 0)]
    crash.claude_report(rep, "0.0.0", events, {"crashes": 3, "gave_up": 1}, names=())
    start = time.monotonic()
    def show():
        _on(desk)
        desktop.message_box(gave_up_text("win32"), GAVE_UP_TITLE, desktop.GAVE_UP_FLAGS)
    box = threading.Thread(target=show, daemon=True, name="giveup-box")
    hwnd = None
    try:
        _on(desk)
        box.start()
        hwnd = find_box(GAVE_UP_TITLE)
        if hwnd is None:
            print("the message box never showed")
            return 1
        time.sleep(0.4)  # painted
        if not hidden and idle_seconds() < time.monotonic() - start:
            print("someone touched the PC during the shot: no picture")
            return 3
        w, h = capture(hwnd, out)
        print(f"picture: {out} ({w}x{h} px, {out.stat().st_size} bytes)")
        return 0
    finally:
        import win32gui
        hwnd = hwnd or find_box(GAVE_UP_TITLE, timeout_s=0.5)
        if hwnd:
            win32gui.PostMessage(hwnd, WM_CLOSE, 0, 0)
        if box.is_alive():
            box.join(5)
        shutil.rmtree(rep, ignore_errors=True)
        if desk is not None and not box.is_alive():
            ctypes.windll.user32.CloseDesktop(ctypes.c_void_p(desk))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
