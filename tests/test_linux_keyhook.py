"""The Linux dictation key (dictado-dbae.3): evdev codes as VK codes, which keys are swallowed, which devices are
grabbed, and the hook process's heartbeat. Fakes only: no real keyboard is read or grabbed here."""
import io
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux code (ecoscribe/platform/linux)")

RCTRL, ESC, KEY_L, KEY_R, KEY_E, KEY_A, KPENTER = 97, 1, 38, 19, 18, 30, 96


def hook(**kw):
    from ecoscribe.platform.linux.keyhook import HookThread
    got = []
    h = HookThread(None, 0xA3, 1.0, emit=got.append, consume=False, **kw)
    return h, got


def test_keymap_matches_the_windows_vk_codes():
    from ecoscribe import config
    from ecoscribe.platform.linux import keymap
    assert keymap.to_vk(RCTRL) == config.KEYS["rctrl"] == 0xA3
    assert keymap.to_vk(70) == config.KEYS["scrolllock"] and keymap.to_vk(119) == config.KEYS["pause"]
    assert keymap.to_vk(183) == config.KEYS["f13"] and keymap.to_vk(194) == config.KEYS["f24"]
    assert keymap.to_vk(ESC) == 0x1B and keymap.to_vk(KEY_L) == ord("L") and keymap.to_vk(KEY_A) == ord("A")
    assert keymap.to_vk(2) == ord("1") and keymap.to_vk(11) == ord("0") and keymap.to_vk(59) == 0x70  # 1, 0, F1
    assert keymap.to_vk(240) == keymap.OFFSET + 240  # unknown keys never collide
    assert keymap.is_mouse_button(0x110) and not keymap.is_mouse_button(0x120)


def test_the_dictation_key_passes_through_and_is_reported():
    h, got = hook()
    assert h.handle(RCTRL, 1, 1.0) is False and h.handle(RCTRL, 0, 1.1) is False  # the desktop sees Right Ctrl too
    assert got == [("down", 0xA3, 1.0), ("up", 0xA3, 1.1)]


def test_esc_is_swallowed_only_while_recording_with_the_key_held():
    rec = {"on": False}
    h, got = hook(swallow_cancel=lambda: rec["on"])
    assert h.handle(ESC, 1, 1.0) is False and h.handle(ESC, 0, 1.0) is False  # a plain Esc
    h.handle(RCTRL, 1, 2.0)
    assert h.handle(ESC, 1, 2.1) is False  # held, but not recording
    h.handle(ESC, 0, 2.2)
    rec["on"] = True
    assert h.handle(ESC, 1, 2.3) is True and h.handle(ESC, 0, 2.4) is True  # its up goes too


def test_l_r_e_with_the_key_held_fire_once_and_never_reach_the_app():
    h, got = hook()
    h.handle(RCTRL, 1, 1.0)
    assert h.handle(KEY_L, 1, 1.1) is True and h.handle(KEY_L, 2, 1.2) is True and h.handle(KEY_L, 0, 1.3) is True
    assert h.handle(KEY_R, 1, 1.4) is True and h.handle(KEY_R, 0, 1.5) is True
    assert h.handle(KEY_E, 1, 1.6) is True and h.handle(KEY_E, 0, 1.7) is True
    kinds = [g[0] for g in got]
    assert kinds.count("lang") == 1 and kinds.count("repaste") == 1 and kinds.count("edit") == 1
    h.handle(RCTRL, 0, 2.0)
    assert h.handle(KEY_L, 1, 2.1) is False  # L alone types an L


def test_a_combo_fires_and_is_eaten():
    from ecoscribe.hotkeys import ComboMatcher
    h, got = hook(combo=ComboMatcher("ctrl+shift+d"))
    h.handle(29, 1, 1.0)  # left Ctrl
    h.handle(42, 1, 1.0)  # left Shift
    assert h.handle(32, 1, 1.1) is True and h.handle(32, 2, 1.2) is True and h.handle(32, 0, 1.3) is True  # D
    assert [g[0] for g in got].count("combo") == 1


def test_numpad_enter_as_a_second_dictation_key():
    h, got = hook(numpad_enter=True)
    assert h.handle(KPENTER, 1, 1.0) is True and h.handle(KPENTER, 0, 1.1) is True
    assert got == [("down", 0xA3, 1.0), ("up", 0xA3, 1.1)]
    h2, _ = hook()
    assert h2.handle(KPENTER, 1, 1.0) is False  # off: it's Enter


def test_a_keyboard_unplugged_mid_press_lets_go():
    h, got = hook()
    h.handle(RCTRL, 1, 1.0)
    h.reset()
    assert got[-1][0] == "up" and not h._toggle_down


def test_which_devices_are_grabbed():
    from ecoscribe.platform.linux.keyhook import classify
    typing = set(range(1, 120))
    assert classify("Some Keyboard", typing) == "keyboard"
    assert classify("Some Mouse", typing | {0x110, 0x111}) == "pointer"  # a receiver that also claims letters
    assert classify("Touchpad", {0x110, 0x14a}) == "pointer"
    assert classify("Power Button", {116}) is None
    assert classify("Ecoscribe pass-through Some Keyboard", typing) is None  # never our own twin
    assert classify("Ecoscribe keyboard", typing) is None
    assert classify("Ecoscribe keyboard", typing, accept_injected=True) == "pointer"  # tests: read, never grabbed


class FakeProc:
    def __init__(self, lines):
        self.stdout = iter(lines)
        self.stdin = io.BytesIO()
        self.pid = 4242
        self.killed = False

    def poll(self):
        return None if not self.killed else -9

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        return 0


def test_client_reads_events_and_the_ready_line():
    from ecoscribe.platform.linux.keyhook import HookClient
    c = HookClient(None, 0xA3, 1.0, spawn=lambda a: None)
    c.line(b"ready 0 no permission to read the keyboard: join the input group\n")
    assert c.ready.is_set() and c.ok is False and "input group" in c.reason
    c.line(b"beat 0 12.5\n")
    c.line(b"down 163 12.6\n")
    assert c._q.get_nowait() == ("down", 163, 12.6)  # the beat is not an event
    assert c._q.empty()


def test_client_kills_a_silent_hook_process(monkeypatch):
    from ecoscribe.platform.linux.keyhook import HookClient
    c = HookClient(None, 0xA3, 1.0, spawn=lambda a: None)
    c.BEAT_STALE_S = 0.2
    c.proc = FakeProc([])
    c._last_line = time.monotonic() - 1
    import threading
    t = threading.Thread(target=c._watch, daemon=True)
    t.start()
    deadline = time.monotonic() + 3
    while not c.proc.killed and time.monotonic() < deadline:
        time.sleep(0.05)
    c._stopping = True
    assert c.proc.killed


def test_hook_args_carry_the_settings():
    from ecoscribe.hotkeys import ComboMatcher
    from ecoscribe.platform.linux.keyhook import HookClient
    c = HookClient(None, 0, 1.0, combo=ComboMatcher("ctrl+shift+d"), numpad_enter=True, command_key="ctrl+shift+e")
    a = c._hook_args()
    assert a[:2] == ["--hook", "0"] and "--hook-numenter" in a
    assert a[a.index("--hook-combo") + 1] == "ctrl+shift+d" and a[a.index("--hook-edit") + 1] == "ctrl+shift+e"
