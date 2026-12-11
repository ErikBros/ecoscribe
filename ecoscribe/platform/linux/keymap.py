"""Linux key codes (evdev, linux/input-event-codes.h) as Windows VK codes.

KeyState (keystate.py), config.KEYS and hotkeys.py speak Windows VK codes. The Linux hook reads evdev codes (key
positions, layout independent, like the Mac's keycodes) and feeds them translated, so the dictation key, Esc cancel,
"another key was pressed", combos and the action letters keep their meaning without a second set of tables.
A key with no VK twin gets OFFSET + its code: it still counts as another key and never collides with a real VK.
"""
from __future__ import annotations

OFFSET = 0x1000

KEY_ESC, KEY_TAB, KEY_ENTER, KEY_KPENTER = 1, 15, 28, 96
KEY_LEFTCTRL, KEY_RIGHTCTRL, KEY_LEFTSHIFT, KEY_RIGHTSHIFT = 29, 97, 42, 54
KEY_LEFTALT, KEY_RIGHTALT, KEY_LEFTMETA, KEY_RIGHTMETA = 56, 100, 125, 126
KEY_L, KEY_R, KEY_E = 38, 19, 18
BTN_MISC, BTN_LEFT, BTN_TASK, BTN_JOYSTICK, BTN_DIGI, BTN_WHEEL = 0x100, 0x110, 0x117, 0x120, 0x140, 0x150

_LETTER_ROWS = ((16, "QWERTYUIOP"), (30, "ASDFGHJKL"), (44, "ZXCVBNM"))
_VK: dict[int, int] = {}
for start, row in _LETTER_ROWS:
    for i, ch in enumerate(row):
        _VK[start + i] = ord(ch)  # VK_A..VK_Z are the ASCII capitals
for i, d in enumerate("1234567890"):
    _VK[2 + i] = ord(d)  # KEY_1..KEY_0 -> VK '1'..'0'
for n in range(1, 11):
    _VK[58 + n] = 0x6F + n  # F1..F10 (KEY_F1 = 59)
_VK[87], _VK[88] = 0x7A, 0x7B  # F11, F12
for n in range(13, 25):
    _VK[183 + n - 13] = 0x7C + n - 13  # F13..F24 (KEY_F13 = 183)
_VK.update({
    KEY_ESC: 0x1B, KEY_TAB: 0x09, KEY_ENTER: 0x0D, 14: 0x08, 57: 0x20,  # Esc, Tab, Enter, Backspace, Space
    KEY_LEFTCTRL: 0xA2, KEY_RIGHTCTRL: 0xA3, KEY_LEFTSHIFT: 0xA0, KEY_RIGHTSHIFT: 0xA1,
    KEY_LEFTALT: 0xA4, KEY_RIGHTALT: 0xA5, KEY_LEFTMETA: 0x5B, KEY_RIGHTMETA: 0x5C,
    70: 0x91, 119: 0x13, 58: 0x14,  # Scroll Lock, Pause, Caps Lock
})


def to_vk(code: int) -> int:
    return _VK.get(code, OFFSET + code)


def is_mouse_button(code: int) -> bool:
    """A mouse, touchpad or pen button press (BTN_MISC..BTN_GEAR_UP, not a joystick or pad): counts like a click."""
    return BTN_MISC <= code < BTN_JOYSTICK or BTN_DIGI <= code < BTN_WHEEL
