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


def test_client_keeps_the_hook_process_after_a_wake_from_sleep():
    """dictado-8poj: at every resume the monotonic clock had gone on 6 to 7 s while every process stood still, so
    the hook read as silent and was killed. When the clock that counts sleep jumped, the silence starts over."""
    from ecoscribe.platform.linux.keyhook import HookClient
    t, w = [100.0], [100.0]  # t: the awake clock, w: the clock that keeps counting in sleep
    c = HookClient(None, 0xA3, 1.0, spawn=lambda a: None)
    c.clock, c.sleep_clock = (lambda: t[0]), (lambda: w[0])
    c.proc = FakeProc([])
    c._last_line = t[0]
    c._look()
    t[0] += 7.0; w[0] += 7200.0 + 7.0  # suspended 2 h; suspend and resume took 7 s of awake time
    c._look()
    assert not c.proc.killed and c._last_line == t[0]
    t[0] += 1.0; w[0] += 1.0
    c.line(b"beat 0 108.0\n")  # the hook beats again
    c._look()
    t[0] += 4.0; w[0] += 4.0  # then a real silence: still killed
    c._look()
    assert c.proc.killed


def test_hook_args_carry_the_settings():
    from ecoscribe.hotkeys import ComboMatcher
    from ecoscribe.platform.linux.keyhook import HookClient
    c = HookClient(None, 0, 1.0, combo=ComboMatcher("ctrl+shift+d"), numpad_enter=True, command_key="ctrl+shift+e")
    a = c._hook_args()
    assert a[:2] == ["--hook", "0"] and "--hook-numenter" in a
    assert a[a.index("--hook-combo") + 1] == "ctrl+shift+d" and a[a.index("--hook-edit") + 1] == "ctrl+shift+e"


class Ev:
    def __init__(self, code, value, ts, typ=1):
        self.type, self.code, self.value, self._ts = typ, code, value, ts

    def timestamp(self):
        return self._ts


class Dev:
    """A grabbed keyboard: what it reads, what is written to it, grab state."""
    name = "Test keyboard"

    def __init__(self, events):
        self.events, self.written, self.grabbed = list(events), [], True

    def read(self):
        evs, self.events = self.events, []
        return evs

    def write(self, typ, code, value):
        self.written.append((typ, code, value))

    def ungrab(self):
        self.grabbed = False


class Twin:
    def __init__(self):
        self.written, self.closed = [], False

    def write(self, typ, code, value):
        self.written.append((typ, code, value))

    def close(self):
        self.closed = True


def grabbed(events, at=100.0):
    h, got = hook(grab=True)
    dev, ui = Dev(events), Twin()
    entry = {"dev": dev, "kind": "keyboard", "ui": ui, "down": set(), "grabbed_at": at}
    return h, got, entry, dev, ui


def test_keys_after_the_grab_pass_through_the_twin():
    h, got, entry, dev, ui = grabbed([Ev(KEY_A, 1, 101.0), Ev(KEY_A, 0, 101.1)])
    h._pump(entry)
    assert [w for w in ui.written if w[0] == 1] == [(1, KEY_A, 1), (1, KEY_A, 0)]
    assert dev.grabbed and dev.written == [] and entry["down"] == set()


def test_events_from_before_the_grab_are_not_passed_on_again():
    """dictado-dbae.18: the desktop got them from the real keyboard already; the twin repeating them would count the
    key down twice."""
    h, got, entry, dev, ui = grabbed([Ev(KEY_A, 1, 99.9), Ev(0, 0, 99.9, typ=0)])
    h._pump(entry)
    assert ui.written == [] and ("down", ord("A"), got[0][2]) == got[0]  # our rules still saw it


def test_a_key_released_that_the_grab_never_saw_go_down_is_released_for_the_desktop():
    """dictado-dbae.18: a key down before the grab and up after it (held through it, or pressed in the gap) stays down
    for the desktop, which then drops that key from the twin for good: let go and put it down and up on the real
    keyboard, so the desktop sees it come up; grab again at the next scan."""
    h, got, entry, dev, ui = grabbed([Ev(KEY_A, 1, 99.9), Ev(KEY_A, 2, 100.2), Ev(KEY_A, 0, 100.3),
                                      Ev(0, 0, 100.3, typ=0)])
    h._pump(entry)
    assert not dev.grabbed and ui.closed and entry["ui"] is None
    assert [w for w in ui.written if w[0] == 1] == []  # neither the repeat nor the up went through the twin
    assert dev.written == [(1, KEY_A, 1), (0, 0, 0), (1, KEY_A, 0), (0, 0, 0)]
    assert [g[:2] for g in got] == [("down", ord("A")), ("up", ord("A"))]  # our rules saw it go down and up
    dev.events = [Ev(KEY_A, 1, 100.4), Ev(KEY_A, 0, 100.4)]  # our own repair, read back: not the user's keys
    h._pump(entry)
    assert len(got) == 2
    dev.events = [Ev(KEY_A, 1, 101.0)]  # the user's next press, while not grabbed: read only
    h._pump(entry)
    assert got[-1][:2] == ("down", ord("A"))


def test_a_grab_waits_while_a_key_is_down_before_and_after_the_twin_is_made(monkeypatch):
    import evdev
    h, got = hook(grab=True)
    made = []

    class D:
        name, keys = "Test keyboard", [[], [KEY_A]]  # free at the first check, A down once the twin exists

        def active_keys(self):
            return self.keys.pop(0)

        def grab(self):
            raise AssertionError("grabbed while a key was down")

    class U:
        def __init__(self):
            made.append(self)
            self.closed = False

        def close(self):
            self.closed = True

    monkeypatch.setattr(evdev, "UInput", type("UI", (), {"from_device": staticmethod(lambda dev, name: U())}))
    entry = {"dev": D(), "kind": "keyboard", "ui": None}
    h._try_grab(entry)
    assert entry["ui"] is None and made[0].closed and not entry.get("no_grab")  # tried again at the next scan


def test_a_rescan_never_reopens_a_device_it_turned_down(tmp_path):
    """dictado-dbae.22: opening every non-keyboard device each RESCAN_S held key releases back (~0.2 s under load).
    A device turned down once is skipped until its node changes (a new device under the same name)."""
    h, _ = hook()
    nodes = {n: tmp_path / n for n in ("event0", "event1", "event2")}
    for p in nodes.values():
        p.write_text("")
    opened = []

    class D:
        def __init__(self, path):
            opened.append(path)
            if path.endswith("event2"):
                raise PermissionError(path)
            self.path, self.name = path, "Test keyboard" if path.endswith("event0") else "HDA HDMI"

        def capabilities(self):
            return {1: list(range(1, 120))} if self.name == "Test keyboard" else {1: [116]}

        def close(self):
            pass

    fake = type("evdev", (), {"list_devices": staticmethod(lambda: [str(p) for p in nodes.values()]),
                              "InputDevice": D})
    h._evdev = lambda: fake
    h.scan()
    assert sorted(opened) == sorted(str(p) for p in nodes.values()) and h.ok
    opened.clear()
    for _ in range(5):
        h.scan()
    assert opened == []  # nothing reopened: not the keyboard, not the turned-down devices
    nodes["event1"].unlink()
    nodes["event1"].write_text("")  # unplugged, and something new got the same name
    h.scan()
    assert opened == [str(nodes["event1"])]


@pytest.fixture
def input_nodes(tmp_path, monkeypatch):
    """A made-up /dev/input for the paste's modifier check: event0 is a keyboard, the rest are not. Yields the
    module, the list of paths opened so far, the keys held on the keyboard, and replug(name)."""
    from types import SimpleNamespace
    from ecoscribe.platform.linux import keys
    names = {"event0": "Test keyboard", "event1": "HDA HDMI", "event2": "Power Button"}
    for n in names:
        (tmp_path / n).write_text("")
    opened, held = [], []

    class D:
        def __init__(self, path):
            opened.append(path.rsplit("/", 1)[1])
            self.name, self.closed, self.gone = names[opened[-1]], False, False
            devices[opened[-1]] = self

        def capabilities(self):
            return {1: list(range(1, 128))} if self.name == "Test keyboard" else {1: [116]}

        def active_keys(self):
            if self.gone:
                raise OSError(19, "No such device")
            return list(held)

        def close(self):
            self.closed = True

    devices: dict[str, D] = {}

    def replug(name):
        if name in devices:
            devices[name].gone = True
        (tmp_path / "new").write_text("")  # made while the old one exists: surely another inode
        (tmp_path / "new").replace(tmp_path / name)

    monkeypatch.setitem(sys.modules, "evdev", SimpleNamespace(InputDevice=D))
    monkeypatch.setattr(keys, "glob", SimpleNamespace(glob=lambda _: [str(tmp_path / n) for n in names]))
    monkeypatch.setattr(keys, "_seen", {}, raising=False)
    return SimpleNamespace(keys=keys, names=names, opened=opened, held=held, devices=devices, replug=replug)


def test_the_modifier_check_opens_each_input_device_once(input_nodes):
    """dictado-xb5c: a paste asks twice, and each time every non-keyboard device was opened again (~0.2 s a time)."""
    n = input_nodes
    assert not n.keys.modifiers_down()
    assert sorted(n.opened) == ["event0", "event1", "event2"]
    n.opened.clear()
    n.held.append(RCTRL)
    assert n.keys.modifiers_down() and n.opened == []  # the held key is still read fresh, with nothing reopened
    assert n.devices["event1"].closed and not n.devices["event0"].closed


def test_the_modifier_check_looks_again_at_a_replugged_device(input_nodes):
    n = input_nodes
    n.keys.modifiers_down()
    n.opened.clear()
    n.replug("event1")
    n.keys.modifiers_down()
    assert n.opened == ["event1"]
    n.opened.clear()
    old = n.devices["event0"]
    n.replug("event0")  # the keyboard itself, back under the same name
    n.held.append(RCTRL)
    assert n.keys.modifiers_down() and n.opened == ["event0"] and old.closed


@pytest.mark.parametrize("uinput", [True, False])
def test_the_input_devices_are_opened_at_start_not_at_the_first_paste(input_nodes, monkeypatch, uinput):
    """Ecoscribe's own keyboard is one of them: made first, and looked at once udev has set its node's rights (which
    changes the node)."""
    n = input_nodes

    def device():
        if not uinput:
            raise PermissionError("/dev/uinput")
        n.names["event3"] = n.keys.PASTE_KEYBOARD
        n.replug("event3")

    monkeypatch.setattr(n.keys, "device", device)
    monkeypatch.setattr(n.keys.time, "sleep", lambda s: n.replug("event3") if uinput else None)
    assert n.keys.warm() is uinput
    assert sorted(n.opened) == sorted(n.names)
    n.opened.clear()
    n.keys.modifiers_down()
    assert n.opened == []
