"""Synthetic keys on Linux: Ecoscribe's own virtual keyboard ("Ecoscribe keyboard", a uinput device), used for
Ctrl+V, Ctrl+Shift+V in terminals, Ctrl+Z, Ctrl+C, Tab and Enter (dictado-dbae.5).

Wayland lets no app type into another; a uinput keyboard is a real keyboard to the desktop. /dev/uinput is the
user's through the desktop's uaccess rule (no group needed). The device is made once and kept: the desktop takes a
moment to start listening to a new keyboard, so the first paste would otherwise be lost. The dictation key's hook
never grabs or counts this device (keyhook.PASTE_KEYBOARD) except in the end-to-end tests.

modifiers_down() reads the real keyboards' held keys (EVIOCGKEY, the kernel's state, works even while the hook
holds the grab), so a paste never fires while the user still holds Ctrl or Shift.
"""
from __future__ import annotations

import glob
import logging
import threading
import time

from .keyhook import OWN_PREFIX, PASTE_KEYBOARD, node_id

log = logging.getLogger(__name__)
KEY_LEFTCTRL, KEY_LEFTSHIFT, KEY_RIGHTCTRL, KEY_RIGHTSHIFT = 29, 42, 97, 54
KEY_LEFTALT, KEY_RIGHTALT, KEY_LEFTMETA, KEY_RIGHTMETA = 56, 100, 125, 126
KEY_V, KEY_C, KEY_Z, KEY_TAB, KEY_ENTER = 47, 46, 44, 15, 28
MODIFIERS = {KEY_LEFTCTRL, KEY_RIGHTCTRL, KEY_LEFTSHIFT, KEY_RIGHTSHIFT, KEY_LEFTALT, KEY_RIGHTALT, KEY_LEFTMETA,
             KEY_RIGHTMETA}
KC_TAB = KEY_TAB
STEP_S = 0.008  # between key events: some apps drop a press and release that arrive in the same frame
WARM_S = 0.25  # a brand-new virtual keyboard: the desktop needs a moment before it listens

_ui = None
_ui_lock = threading.Lock()
_born = 0.0


def device():
    """The virtual keyboard, made on first use."""
    global _ui, _born
    with _ui_lock:
        if _ui is None:
            from evdev import UInput, ecodes
            _ui = UInput({ecodes.EV_KEY: sorted({*MODIFIERS, KEY_V, KEY_C, KEY_Z, KEY_TAB, KEY_ENTER})},
                         name=PASTE_KEYBOARD)
            _born = time.monotonic()
        return _ui


def warm() -> bool:
    """Make the keyboard now (at start), so the first paste isn't the desktop's first sight of it, and look through
    the input devices once, so the first paste doesn't wait for that either."""
    try:
        device()
        ok = True
    except Exception as e:
        log.warning("no virtual keyboard (%s): dictation stays on the clipboard", e)
        ok = False
    if ok:
        time.sleep(WARM_S)  # udev sets the new node's rights, which would make it look like another device
    modifiers_down()
    return ok


def send_keys(events: list[tuple[int, bool]], dev=None, sleep=time.sleep) -> int:
    """Press and release keys in order: [(code, down), ...]. Returns how many were sent."""
    ui = dev or device()
    if dev is None and time.monotonic() - _born < WARM_S:
        sleep(WARM_S - (time.monotonic() - _born))
    n = 0
    for code, down in events:
        ui.write(1, code, 1 if down else 0)  # EV_KEY
        ui.syn()
        n += 1
        sleep(STEP_S)
    return n


def chord(mods: list[int], key: int, dev=None, sleep=time.sleep) -> int:
    seq = [(m, True) for m in mods] + [(key, True), (key, False)] + [(m, False) for m in reversed(mods)]
    return send_keys(seq, dev, sleep)


def paste(terminal: bool = False) -> int:
    return chord([KEY_LEFTCTRL, KEY_LEFTSHIFT] if terminal else [KEY_LEFTCTRL], KEY_V)


def copy(terminal: bool = False) -> int:
    return chord([KEY_LEFTCTRL, KEY_LEFTSHIFT] if terminal else [KEY_LEFTCTRL], KEY_C)


def undo() -> int:
    return chord([KEY_LEFTCTRL], KEY_Z)


def press_enter() -> None:
    chord([], KEY_ENTER)


def press_tab() -> None:
    chord([], KEY_TAB)


# path -> (node id, the open keyboard, or None for a device that isn't one). Each is opened once, until its node
# changes: opening the 10-15 other devices at every check cost ~0.2 s, twice per paste (dictado-xb5c).
_seen: dict[str, tuple] = {}
_seen_lock = threading.Lock()  # warm() runs in its own thread at start


def _keyboards():
    """The real keyboards (not Ecoscribe's own devices), opened read-only for their held-key state."""
    import evdev
    with _seen_lock:
        nodes = {p: node_id(p) for p in glob.glob("/dev/input/event*")}
        for old in [p for p, (node, _) in _seen.items() if nodes.get(p) != node]:  # unplugged, or a new device there
            dev = _seen.pop(old)[1]
            try:
                if dev is not None:
                    dev.close()
            except Exception:
                pass
        for p in nodes.keys() - _seen.keys():
            try:
                d = evdev.InputDevice(p)
            except OSError:
                continue
            keys = set(d.capabilities().get(1, []))
            if d.name.startswith(OWN_PREFIX) or not ({KEY_LEFTCTRL, KEY_V} <= keys):
                d.close()
                d = None
            _seen[p] = (nodes[p], d)
        return [d for _, d in _seen.values() if d is not None]


def modifiers_down() -> bool:
    """Is Ctrl, Shift, Alt or Super held on a real keyboard right now?"""
    try:
        for d in _keyboards():
            try:
                if MODIFIERS & set(d.active_keys()):
                    return True
            except OSError:
                continue
    except Exception:
        log.debug("modifier state unreadable", exc_info=True)
    return False
