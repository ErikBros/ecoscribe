"""deliver on Linux: put the transcript wherever the cursor is now (see ecoscribe/deliver.py, dictado-dbae.5).

The clipboard through wl-clipboard (wl-copy marks the text sensitive, so Klipper and other clipboard histories leave
it out), then Ctrl+V from Ecoscribe's own virtual keyboard (keys.py); a terminal gets Ctrl+Shift+V. The previous
clipboard text comes back 0.8 s later unless someone copied since. The app in front comes from KWin (kwin.py).
"""
from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from urllib.parse import quote

from . import keys, kwin
from .keys import press_enter, press_tab  # noqa: F401  (through deliver.py)

log = logging.getLogger(__name__)
TIMEOUT_S = 2.0

# Linux terminals by .desktop name or window class (lowercase, last part): Ctrl+Shift+V pastes, Ctrl+Z is a signal.
TERMINALS = set("""konsole yakuake gnome-terminal terminal ptyxis kgx console kitty alacritty foot footclient wezterm
    wezterm-gui ghostty xterm uxterm urxvt rxvt tilix terminator xfce4-terminal mate-terminal lxterminal qterminal
    terminology blackbox contour cool-retro-term st warp tabby hyper""".split())


@dataclass
class DeliveryResult:
    pasted: bool
    target_exe: str
    reason: str
    waited_ms: int = 0
    window: int = 0  # the window it was pasted into ("scratch that" undoes only there)


class ClipboardBusy(Exception):
    pass


def _env() -> dict:
    """wl-clipboard needs the Wayland socket: the background app's Qt runs on XWayland, the session is Wayland."""
    env = dict(os.environ)
    if not env.get("WAYLAND_DISPLAY"):
        env["WAYLAND_DISPLAY"] = "wayland-0"
    return env


def _read(run=subprocess.run) -> tuple[str | None, bool]:
    """(text or None, the clipboard holds something that is not text)."""
    try:
        types = run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=TIMEOUT_S, env=_env())
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ClipboardBusy(str(e)) from e
    listed = [t.strip() for t in (types.stdout or "").splitlines() if t.strip()]
    if types.returncode != 0 or not listed:
        return None, False  # empty clipboard
    if not any(t.startswith("text/plain") or t in ("UTF8_STRING", "STRING", "TEXT") for t in listed):
        return None, True
    try:
        r = run(["wl-paste", "--no-newline", "--type", "text/plain;charset=utf-8"], capture_output=True,
                timeout=TIMEOUT_S, env=_env())
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ClipboardBusy(str(e)) from e
    if r.returncode != 0:
        r = run(["wl-paste", "--no-newline"], capture_output=True, timeout=TIMEOUT_S, env=_env())
    return (r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None), False


def get_clipboard_text() -> str | None:
    try:
        return _read()[0]
    except ClipboardBusy:
        return None


def _copy(data: bytes, mime: str, sensitive: bool, popen=subprocess.Popen) -> None:
    cmd = ["wl-copy", "--type", mime] + (["--sensitive"] if sensitive else [])
    try:  # no pipes but stdin: wl-copy forks a server that serves the paste and keeps any inherited pipe open
        p = popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_env(),
                  start_new_session=True)
        p.stdin.write(data)
        p.stdin.close()
        code = p.wait(timeout=TIMEOUT_S)  # the parent exits once the server holds the text
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ClipboardBusy(str(e)) from e
    if code:
        raise ClipboardBusy(f"wl-copy exit {code}")


def set_clipboard_text(s: str | None, private: bool = True, run=subprocess.run, popen=subprocess.Popen) -> None:
    if s is None:
        try:
            run(["wl-copy", "--clear"], capture_output=True, timeout=TIMEOUT_S, env=_env())
        except (OSError, subprocess.TimeoutExpired) as e:
            raise ClipboardBusy(str(e)) from e
        return
    _copy(s.encode("utf-8"), "text/plain;charset=utf-8", private, popen)


def set_clipboard_files(paths, popen=subprocess.Popen) -> None:
    """Files on the clipboard, as the file manager copies them (text/uri-list): Ctrl+V in a chat attaches them
    (Share in Slack, dictado-pnuy)."""
    uris = "".join("file://" + quote(os.path.abspath(str(p))) + "\r\n" for p in paths)
    _copy(uris.encode(), "text/uri-list", False, popen)


def foreground_exe() -> str:
    """The app in front, by its .desktop name (konsole, firefox, slack); empty when KWin can't say."""
    return kwin.app_name(kwin.active_window())


def foreground_window() -> int:
    w = kwin.active_window()
    return kwin.window_id(w.get("id", "")) if w else 0


def is_terminal(app: str) -> bool:
    return (app or "").lower() in TERMINALS


def focus_kind() -> str:
    """"text" / "other" / "unknown" for whatever has keyboard focus (context.focus_kind: AT-SPI when Settings reads
    inside windows, else unknown and the text is pasted, as before the check existed on Windows)."""
    from .context import focus_kind as kind
    try:
        return kind()
    except Exception:
        log.debug("focus check failed", exc_info=True)
        return "unknown"


def _wait_modifiers_released(max_s: float = 1.5) -> int:
    t0 = time.monotonic()
    while time.monotonic() - t0 < max_s and keys.modifiers_down():
        time.sleep(0.02)
    return int((time.monotonic() - t0) * 1000)


def deliver(text: str, restore_delay_s: float = 0.8) -> DeliveryResult:
    if not text:
        return DeliveryResult(False, "", "empty")
    exe = foreground_exe()
    try:
        prior, had_non_text = _read()
        set_clipboard_text(text, private=True)
    except Exception:
        log.exception("clipboard write failed")
        return DeliveryResult(False, exe, "clipboard_busy")
    waited = _wait_modifiers_released()
    if keys.modifiers_down():
        return DeliveryResult(False, exe, "modifier_held", waited)
    exe = foreground_exe() or exe
    if focus_kind() == "other":
        return DeliveryResult(False, exe, "no_text_box", waited)
    try:
        keys.paste(terminal=is_terminal(exe))
    except Exception:
        log.exception("paste keys failed (no virtual keyboard?)")
        return DeliveryResult(False, exe, "blocked", waited)
    if not had_non_text:
        threading.Timer(restore_delay_s, _restore, args=(prior, text)).start()
    return DeliveryResult(True, exe, "ok", waited, window=foreground_window())


def copy_selection(timeout_s: float = 0.5) -> str | None:
    """The text selected in the front app, by Ctrl+C (Ctrl+Shift+C in a terminal); the clipboard text is put back
    after. None when nothing was copied (no selection) or keys can't be sent (command mode)."""
    _wait_modifiers_released()
    if keys.modifiers_down():
        return None
    try:
        prior, had_non_text = _read()
        marker = f"⁣ecoscribe-{time.monotonic_ns()}"  # an invisible marker: a copy that changes nothing is seen
        set_clipboard_text(marker, private=True)
        keys.copy(terminal=is_terminal(foreground_exe()))
    except Exception:
        log.exception("copying the selection failed")
        return None
    end = time.monotonic() + timeout_s
    text = marker
    while time.monotonic() < end:
        time.sleep(0.03)
        text = get_clipboard_text()
        if text != marker:
            break
    try:
        if not had_non_text:
            set_clipboard_text(prior, private=False)
    except Exception:
        log.exception("clipboard restore after copying the selection failed")
    return None if text in (None, marker, "") else text


def undo_paste() -> bool:
    """Ctrl+Z in the app with focus: one paste is one undo step in text boxes. Never in a terminal (Ctrl+Z
    suspends the program there)."""
    _wait_modifiers_released()
    if keys.modifiers_down() or is_terminal(foreground_exe()):
        return False
    try:
        return keys.undo() == 4
    except Exception:
        log.exception("undo keys failed")
        return False


def _restore(prior: str | None, ours: str) -> None:
    try:
        if get_clipboard_text() != ours:
            return  # someone copied something new since; leave it
        set_clipboard_text(prior, private=False)
    except Exception:
        log.exception("clipboard restore failed")
